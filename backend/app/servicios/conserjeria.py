"""HU06 Agenda de conserjería: agenda del día, entrega, devolución y daños con foto opcional.

RegistroUso.registrarEntrega(conserje) y RegistroUso.registrarDevolucion(dano, detalle, foto).
Cada registro guarda al conserje, la fecha y la hora, y queda en la auditoría (RF11, RNF03).
"""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from ..config import config
from ..db import ejecutar, fila
from ..dominio.reglas import dia_local
from ..errores import ErrorNegocio, no_encontrado
from ..repositorios import reservas as repo
from ..seguridad.autorizacion import UsuarioActual
from . import auditoria, correo
from .almacenamiento import almacenamiento, metadatos, nueva_clave, procesar_foto
from .correo import Correo
from .reservas import cache

MINIMO_DETALLE_DANO = 10


def agenda(conn: Connection, dia: date) -> list[dict[str, Any]]:
    inicio, fin = dia_local(dia, config().zona)
    resultado = []
    for r in repo.agenda(conn, inicio, fin):
        if r["estado"] == "inasistencia":
            situacion = "inasistencia"
        elif r["devolucion_en"]:
            situacion = "devuelto"
        elif r["entrega_en"]:
            situacion = "entregado"
        else:
            situacion = "pendiente"
        resultado.append(r | {"situacion": situacion})
    return resultado


def _reserva(conn: Connection, reserva_id: UUID) -> dict[str, Any]:
    reserva = repo.obtener(conn, reserva_id, bloquear=True)
    if reserva is None:
        raise no_encontrado("La reserva")
    return reserva


def registrar_entrega(conn: Connection, conserje: UsuarioActual, reserva_id: UUID) -> dict[str, Any]:
    reserva = _reserva(conn, reserva_id)
    if reserva["estado"] != "confirmada":
        raise ErrorNegocio(409, "Solo se entrega un espacio con reserva confirmada.", "estado")
    if repo.registro_uso(conn, reserva_id):
        raise ErrorNegocio(409, "La entrega de esta reserva ya está registrada.", "duplicado")
    registro = fila(conn, """
        INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en) VALUES (:r, :c, now())
        RETURNING id, entrega_en""", r=reserva_id, c=conserje.id)
    auditoria.registrar(conn, conserje.id, "crear", "registro_uso", registro["id"],  # type: ignore[index]
                        {"reserva": reserva["codigo"], "entrega_en": registro["entrega_en"]})  # type: ignore
    return {"reserva_id": reserva_id, "entrega_en": registro["entrega_en"]}  # type: ignore[index]


def _registro_abierto(conn: Connection, reserva_id: UUID) -> dict[str, Any]:
    registro = repo.registro_uso(conn, reserva_id)
    if registro is None or registro["entrega_en"] is None:
        raise ErrorNegocio(409, "Primero registra la entrega del espacio.", "sin_entrega")
    if registro["devolucion_en"] is not None:
        raise ErrorNegocio(409, "La devolución de esta reserva ya está registrada.", "duplicado")
    return registro


def subir_foto(conn: Connection, conserje: UsuarioActual, reserva_id: UUID, datos: bytes) -> str:
    """Sube primero la foto; la clave se guarda después con el registro de devolución."""
    _reserva(conn, reserva_id)
    _registro_abierto(conn, reserva_id)
    foto = procesar_foto(datos)
    clave = nueva_clave(reserva_id, foto.extension)
    almacenamiento().guardar(clave, foto.datos, foto.tipo_contenido, metadatos(foto.datos, conserje.id))
    return clave


def registrar_devolucion(conn: Connection, conserje: UsuarioActual, reserva_id: UUID, dano: bool,
                         dano_detalle: str | None, foto_clave: str | None) -> tuple[dict[str, Any], list[Correo]]:
    reserva = _reserva(conn, reserva_id)
    _registro_abierto(conn, reserva_id)
    detalle = (dano_detalle or "").strip() or None
    if dano and (detalle is None or len(detalle) < MINIMO_DETALLE_DANO):
        raise ErrorNegocio(422, f"Describe el daño con al menos {MINIMO_DETALLE_DANO} caracteres.", "dano_detalle")
    if not dano:
        detalle, foto_clave = None, None
    registro = fila(conn, """
        UPDATE registro_uso SET devolucion_en = now(), dano = :dano, dano_detalle = :det, foto_clave = :foto
         WHERE reserva_id = :r RETURNING id, entrega_en, devolucion_en""",
                    r=reserva_id, dano=dano, det=detalle, foto=foto_clave)
    ejecutar(conn, "UPDATE reserva SET estado = 'usada' WHERE id = :r AND estado = 'confirmada'", r=reserva_id)
    auditoria.registrar(conn, conserje.id, "modificar", "registro_uso", registro["id"],  # type: ignore[index]
                        {"reserva": reserva["codigo"], "devolucion_en": registro["devolucion_en"],  # type: ignore
                         "dano": dano, "foto": foto_clave is not None})
    cache.invalidar(reserva["espacio_id"])
    correos: list[Correo] = []
    if dano:
        correos.append(correo.dano_registrado(repo.correos_administradores(conn), reserva["codigo"],
                                              reserva["espacio"], reserva["departamento"], reserva["inicio"],
                                              detalle or "", foto_clave is not None))
    return {"reserva_id": reserva_id, "devolucion_en": registro["devolucion_en"], "dano": dano}, correos  # type: ignore


def ver_registro(conn: Connection, reserva_id: UUID) -> dict[str, Any]:
    reserva = repo.obtener(conn, reserva_id)
    if reserva is None:
        raise no_encontrado("La reserva")
    registro = repo.registro_uso(conn, reserva_id)
    return {"reserva": {k: reserva[k] for k in ("id", "codigo", "espacio", "departamento", "inicio", "fin",
                                                 "estado")},
            "registro": None if registro is None else {
                k: registro[k] for k in ("entrega_en", "devolucion_en", "dano", "dano_detalle", "foto_clave",
                                         "conserje")}}


def url_foto(conn: Connection, reserva_id: UUID, clave: str) -> dict[str, Any]:
    registro = repo.registro_uso(conn, reserva_id)
    if registro is None or registro["foto_clave"] != clave:
        raise no_encontrado("La foto")
    url, vence = almacenamiento().url_firmada(clave)
    return {"url": url, "vence_en": vence}
