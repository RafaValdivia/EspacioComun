"""Servicios del administrador.

HU03 Configurar reglas de uso (RF09, RF10): espacios, reglas con vigencia, bloqueos y auditoría.
HU04 / RF01: validar residentes con el listado de la administración y desactivar
cuentas que dejan el condominio (reservas futuras canceladas e historial anonimizado).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError

from ..db import ejecutar, error_postgres, fila, filas
from ..errores import ErrorNegocio, no_encontrado
from ..repositorios import espacios as repo_espacios
from ..repositorios import reservas as repo
from ..seguridad import contrasenas
from ..seguridad.autorizacion import UsuarioActual, cerrar_todas
from . import auditoria, correo
from .correo import Correo
from .reservas import cache

CAMPOS_ESPACIO = ("nombre", "tipo", "capacidad", "descripcion", "foto_url", "activo")


# --- Espacios y reglas (RF09) ---------------------------------------------
def _validar_regla(datos: dict[str, Any]) -> None:
    if datos["hora_fin"] <= datos["hora_inicio"]:
        raise ErrorNegocio(422, "La hora de término debe ser posterior a la hora de inicio.", "regla_horario")
    ventana = (datetime.combine(datetime.min, datos["hora_fin"]) -
               datetime.combine(datetime.min, datos["hora_inicio"])).total_seconds() / 60
    if datos["duracion_bloque_min"] > ventana:
        raise ErrorNegocio(422, "La duración del bloque no cabe en el horario disponible.", "regla_duracion")


def crear_espacio(conn: Connection, admin: UsuarioActual, espacio: dict[str, Any],
                  regla: dict[str, Any]) -> dict[str, Any]:
    _validar_regla(regla)
    try:
        with conn.begin_nested():
            nuevo = fila(conn, """
                INSERT INTO espacio (nombre, tipo, capacidad, descripcion, foto_url, activo)
                VALUES (:nombre, :tipo, :capacidad, :descripcion, :foto_url, :activo) RETURNING *""", **espacio)
    except DBAPIError as exc:
        if error_postgres(exc)[1] == "espacio_nombre_key":
            raise ErrorNegocio(409, "Ya existe un espacio con ese nombre.", "nombre") from exc
        raise
    repo_espacios.insertar_regla(conn, nuevo["id"], regla)  # type: ignore[index]
    auditoria.registrar(conn, admin.id, "crear", "espacio", nuevo["id"], espacio | regla)  # type: ignore[index]
    return nuevo  # type: ignore[return-value]


def editar_espacio(conn: Connection, admin: UsuarioActual, espacio_id: UUID, datos: dict[str, Any]) -> dict:
    anterior = repo_espacios.obtener(conn, espacio_id)
    if anterior is None:
        raise no_encontrado("El espacio")
    try:
        with conn.begin_nested():
            nuevo = fila(conn, """
                UPDATE espacio SET nombre = :nombre, tipo = :tipo, capacidad = :capacidad,
                       descripcion = :descripcion, foto_url = :foto_url, activo = :activo
                 WHERE id = :id RETURNING *""", id=espacio_id, **datos)
    except DBAPIError as exc:
        if error_postgres(exc)[1] == "espacio_nombre_key":
            raise ErrorNegocio(409, "Ya existe un espacio con ese nombre.", "nombre") from exc
        raise
    detalle = auditoria.cambios({k: anterior[k] for k in CAMPOS_ESPACIO}, datos)
    if detalle:
        auditoria.registrar(conn, admin.id, "modificar", "espacio", espacio_id, detalle)
    cache.invalidar(espacio_id)
    return nuevo  # type: ignore[return-value]


def cambiar_reglas(conn: Connection, admin: UsuarioActual, espacio_id: UUID, datos: dict[str, Any]) -> dict:
    """El cambio crea una nueva vigencia: solo afecta a las reservas nuevas (HU03, criterio 2)."""
    if not repo_espacios.existe(conn, espacio_id):
        raise no_encontrado("El espacio")
    _validar_regla(datos)
    anterior = repo_espacios.regla_vigente(conn, espacio_id) or {}
    nueva = repo_espacios.insertar_regla(conn, espacio_id, datos)
    detalle = auditoria.cambios({k: anterior.get(k) for k in repo_espacios.CAMPOS_REGLA}, datos)
    auditoria.registrar(conn, admin.id, "modificar", "regla_espacio", nueva["id"], detalle or {"sin_cambios": True})
    cache.invalidar(espacio_id)
    return nueva


# --- Bloqueos (RF10) ------------------------------------------------------
def crear_bloqueo(conn: Connection, admin: UsuarioActual, espacio_id: UUID, inicio: datetime, fin: datetime,
                  motivo: str) -> tuple[dict[str, Any], list[Correo]]:
    espacio = repo_espacios.obtener(conn, espacio_id)
    if espacio is None:
        raise no_encontrado("El espacio")
    if fin <= inicio:
        raise ErrorNegocio(422, "El término del bloqueo debe ser posterior al inicio.", "periodo")
    afectadas = filas(conn, "SELECT * FROM crear_bloqueo(:e, tstzrange(:i, :f, '[)'), :m, :u)",
                      e=espacio_id, i=inicio, f=fin, m=motivo, u=admin.id)
    bloqueo_id = afectadas[0]["bloqueo_id"]
    canceladas = [a for a in afectadas if a["reserva_id"] is not None]
    correos: list[Correo] = []
    for a in canceladas:
        r = repo.obtener(conn, a["reserva_id"])
        destinatarios = repo.correos_departamento(conn, a["departamento_id"])
        if r:
            correos.append(correo.cancelada_por_bloqueo(destinatarios, r["codigo"], r["espacio"], r["inicio"],
                                                        r["fin"], motivo))
    auditoria.registrar(conn, admin.id, "bloquear", "bloqueo", bloqueo_id,
                        {"espacio": espacio["nombre"], "inicio": inicio, "fin": fin, "motivo": motivo,
                         "reservas_canceladas": [a["codigo"] for a in canceladas]})
    cache.invalidar(espacio_id)
    return {"id": bloqueo_id, "reservas_canceladas": [a["codigo"] for a in canceladas]}, correos


def eliminar_bloqueo(conn: Connection, admin: UsuarioActual, bloqueo_id: UUID) -> None:
    borrado = fila(conn, """DELETE FROM bloqueo WHERE id = :id
                            RETURNING espacio_id, lower(periodo) AS inicio, upper(periodo) AS fin, motivo""",
                   id=bloqueo_id)
    if borrado is None:
        raise no_encontrado("El bloqueo")
    auditoria.registrar(conn, admin.id, "eliminar", "bloqueo", bloqueo_id, borrado)
    cache.invalidar(borrado["espacio_id"])


# --- Validación de residentes (RF01) --------------------------------------
def solicitudes(conn: Connection, estado: str) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT u.id, u.nombre, u.correo, u.telefono, u.tipo_residente, u.estado, u.consentimiento_en,
               u.eliminacion_solicitada_en, d.torre, d.numero
          FROM usuario u JOIN departamento d ON d.id = u.departamento_id
         WHERE u.rol = 'residente' AND u.estado = :estado
         ORDER BY u.consentimiento_en""", estado=estado)


def validar(conn: Connection, admin: UsuarioActual, usuario_id: UUID, aprobar: bool) -> list[Correo]:
    """Usuario.validarCuenta(admin): la cuenta pendiente se activa o se rechaza."""
    u = fila(conn, "SELECT * FROM usuario WHERE id = :id AND rol = 'residente' FOR UPDATE", id=usuario_id)
    if u is None:
        raise no_encontrado("La solicitud")
    if u["estado"] != "pendiente":
        raise ErrorNegocio(409, "La solicitud ya fue revisada.", "estado")
    if aprobar:
        ejecutar(conn, "UPDATE usuario SET estado = 'activo' WHERE id = :id", id=usuario_id)
        auditoria.registrar(conn, admin.id, "validar", "usuario", usuario_id, {"estado": ["pendiente", "activo"]})
        return [correo.cuenta_activada(u["correo"], u["nombre"])]
    # Rechazo: los datos no se conservan sin una finalidad (Ley 19.628 y Ley 21.719)
    _anonimizar(conn, usuario_id)
    auditoria.registrar(conn, admin.id, "validar", "usuario", usuario_id,
                        {"estado": ["pendiente", "bloqueado"], "resultado": "rechazada"})
    return []


def _anonimizar(conn: Connection, usuario_id: UUID) -> None:
    ejecutar(conn, """
        UPDATE usuario SET nombre = 'Cuenta eliminada', correo = :c, telefono = NULL, estado = 'bloqueado',
               hash_contrasena = :h, totp_secreto_cifrado = NULL, totp_activo = false,
               eliminacion_solicitada_en = NULL
         WHERE id = :id""", id=usuario_id, c=f"eliminada-{uuid4()}@anonimo.invalid",
             h=contrasenas.hashear(uuid4().hex + uuid4().hex))
    cerrar_todas(conn, usuario_id)


def desactivar(conn: Connection, admin: UsuarioActual, usuario_id: UUID) -> dict[str, Any]:
    """Cuentas que dejan el condominio: las reservas futuras se cancelan y el historial se anonimiza."""
    u = fila(conn, "SELECT * FROM usuario WHERE id = :id FOR UPDATE", id=usuario_id)
    if u is None or u["rol"] != "residente":
        raise no_encontrado("El residente")
    if u["estado"] != "activo":
        raise ErrorNegocio(409, "La cuenta no está activa.", "estado")
    canceladas = filas(conn, """
        UPDATE reserva SET estado = 'cancelada', cancelada_en = now()
         WHERE usuario_id = :id AND estado = 'confirmada' AND lower(periodo) > now()
        RETURNING codigo, espacio_id""", id=usuario_id)
    _anonimizar(conn, usuario_id)
    for c in canceladas:
        cache.invalidar(c["espacio_id"])
    auditoria.registrar(conn, admin.id, "eliminar", "usuario", usuario_id,
                        {"estado": ["activo", "bloqueado"], "anonimizado": True,
                         "reservas_canceladas": [c["codigo"] for c in canceladas]})
    return {"reservas_canceladas": [c["codigo"] for c in canceladas]}


# --- Auditoría y daños --------------------------------------------------------
def listar_auditoria(conn: Connection, entidad: str | None, limite: int) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT a.id, a.fecha_hora, u.nombre AS usuario, a.accion, a.entidad, a.entidad_id, a.detalle
          FROM auditoria a JOIN usuario u ON u.id = a.usuario_id
         WHERE (CAST(:ent AS text) IS NULL OR a.entidad = :ent)
         ORDER BY a.fecha_hora DESC, a.id DESC LIMIT :lim""", ent=entidad, lim=limite)


def danos(conn: Connection, desde: datetime, hasta: datetime) -> list[dict[str, Any]]:
    """Daños del período con la clave de su foto (consulta integrada de la sección 3.6.3)."""
    return filas(conn, """
        SELECT r.id AS reserva_id, r.codigo, e.nombre AS espacio,
               coalesce(d.torre || '-', '') || d.numero AS departamento,
               lower(r.periodo) AS inicio, u.devolucion_en, u.dano_detalle, u.foto_clave
          FROM registro_uso u
          JOIN reserva r ON r.id = u.reserva_id
          JOIN espacio e ON e.id = r.espacio_id
          JOIN departamento d ON d.id = r.departamento_id
         WHERE u.dano AND u.devolucion_en >= :d AND u.devolucion_en < :h
         ORDER BY u.devolucion_en DESC""", d=desde, h=hasta)


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def periodo_por_defecto() -> tuple[datetime, datetime]:
    fin = ahora() + timedelta(days=1)
    return fin - timedelta(days=31), fin
