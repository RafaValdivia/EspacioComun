"""HU04 Acceso validado y datos protegidos (RF01, RF02, RNF02, RNF03).

Registro pendiente con consentimiento, inicio de sesión con bloqueo tras 5
intentos fallidos (15 minutos), doble factor TOTP obligatorio para el
administrador, recuperación de contraseña con enlace de un solo uso y
derechos sobre los datos («Mis datos»).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import Response
from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError

from ..config import config
from ..db import ejecutar, error_postgres, fila, valor
from ..errores import ErrorNegocio
from ..repositorios import reservas as repo
from ..seguridad import contrasenas, tokens
from ..seguridad.autorizacion import UsuarioActual, cerrar_sesion, cerrar_todas, crear_sesion
from . import auditoria, correo
from .correo import Correo

MENSAJE_CREDENCIALES = "Correo o contraseña incorrectos."


@dataclass
class Resultado:
    error: ErrorNegocio | None = None
    correos: list[Correo] = field(default_factory=list)
    datos: dict[str, Any] = field(default_factory=dict)


def _minutos_restantes(hasta: datetime) -> int:
    return max(1, int((hasta - datetime.now(timezone.utc)).total_seconds() // 60) + 1)


def _bloqueado(u: dict[str, Any]) -> ErrorNegocio | None:
    if u["bloqueado_hasta"] and u["bloqueado_hasta"] > datetime.now(timezone.utc):
        return ErrorNegocio(423, f"Tu cuenta está bloqueada temporalmente. Intenta en "
                                 f"{_minutos_restantes(u['bloqueado_hasta'])} minutos.", "cuenta_bloqueada")
    return None


def _intento_fallido(conn: Connection, u: dict[str, Any], mensaje: str = MENSAJE_CREDENCIALES) -> Resultado:
    """Usuario.bloquearTemporalmente(15): tras 5 intentos fallidos seguidos se bloquea y se avisa."""
    c = config()
    intentos = u["intentos_fallidos"] + 1
    auditoria.registrar(conn, u["id"], "ingresar", "usuario", u["id"], {"resultado": "fallido", "intento": intentos})
    if intentos >= c.intentos_maximos:
        ejecutar(conn, """UPDATE usuario SET intentos_fallidos = 0,
                                 bloqueado_hasta = now() + make_interval(mins => :m) WHERE id = :id""",
                 m=c.minutos_bloqueo, id=u["id"])
        auditoria.registrar(conn, u["id"], "bloquear", "usuario", u["id"],
                            {"motivo": "intentos fallidos", "minutos": c.minutos_bloqueo})
        return Resultado(
            ErrorNegocio(423, f"Bloqueamos tu cuenta por {c.minutos_bloqueo} minutos tras {c.intentos_maximos} "
                              f"intentos fallidos. Te avisamos por correo.", "cuenta_bloqueada"),
            [correo.cuenta_bloqueada(u["correo"], u["nombre"]),
             correo.alerta_bloqueo_admin(repo.correos_administradores(conn), u["correo"])])
    ejecutar(conn, "UPDATE usuario SET intentos_fallidos = :n WHERE id = :id", n=intentos, id=u["id"])
    return Resultado(ErrorNegocio(401, mensaje, "credenciales"))


def ingresar(conn: Connection, correo_: str, contrasena: str, respuesta: Response) -> Resultado:
    """Usuario.autenticar(contraseña)."""
    u = fila(conn, "SELECT * FROM usuario WHERE lower(correo) = lower(:c) FOR UPDATE", c=correo_.strip())
    if u is None:
        contrasenas.verificar(None, contrasena)  # mismo tiempo de respuesta exista o no la cuenta
        return Resultado(ErrorNegocio(401, MENSAJE_CREDENCIALES, "credenciales"))
    if bloqueo := _bloqueado(u):
        return Resultado(bloqueo)
    if not contrasenas.verificar(u["hash_contrasena"], contrasena):
        return _intento_fallido(conn, u)
    if u["estado"] == "pendiente":
        return Resultado(ErrorNegocio(403, "Tu cuenta está pendiente hasta que la administración valide tu "
                                           "departamento. Te avisaremos por correo.", "cuenta_pendiente"))
    if u["estado"] != "activo":
        return Resultado(ErrorNegocio(403, "Tu cuenta no está habilitada. Contacta a la administración.",
                                      "cuenta_inactiva"))
    ejecutar(conn, "UPDATE usuario SET intentos_fallidos = 0, bloqueado_hasta = NULL WHERE id = :id", id=u["id"])
    requiere = u["rol"] == "administrador" or u["totp_activo"]
    crear_sesion(conn, u["id"], u["rol"], requiere, respuesta)
    if not requiere:
        auditoria.registrar(conn, u["id"], "ingresar", "usuario", u["id"], {"resultado": "exitoso"})
    return Resultado(datos={"requiere_segundo_factor": requiere,
                            "configurar_segundo_factor": requiere and not u["totp_activo"],
                            "rol": u["rol"]})


def _usuario_para_actualizar(conn: Connection, usuario_id: UUID) -> dict[str, Any]:
    return fila(conn, "SELECT * FROM usuario WHERE id = :id FOR UPDATE", id=usuario_id)  # type: ignore


def verificar_segundo_factor(conn: Connection, sesion: UsuarioActual, codigo: str, respuesta: Response) -> Resultado:
    u = _usuario_para_actualizar(conn, sesion.id)
    if bloqueo := _bloqueado(u):
        return Resultado(bloqueo)
    if not u["totp_activo"]:
        return Resultado(ErrorNegocio(409, "Primero configura el doble factor.", "configurar_segundo_factor"))
    secreto = tokens.descifrar_secreto(u["totp_secreto_cifrado"] or "")
    if not secreto or not tokens.verificar_totp(secreto, codigo):
        return _intento_fallido(conn, u, "El código de doble factor no es correcto.")
    ejecutar(conn, "UPDATE usuario SET intentos_fallidos = 0 WHERE id = :id", id=u["id"])
    cerrar_sesion(conn, sesion.sesion_id)
    crear_sesion(conn, u["id"], u["rol"], False, respuesta)
    auditoria.registrar(conn, u["id"], "ingresar", "usuario", u["id"], {"resultado": "exitoso", "doble_factor": True})
    return Resultado(datos={"rol": u["rol"]})


def configurar_segundo_factor(conn: Connection, sesion: UsuarioActual) -> dict[str, Any]:
    u = _usuario_para_actualizar(conn, sesion.id)
    if u["totp_activo"]:
        raise ErrorNegocio(409, "El doble factor ya está activo.", "segundo_factor_activo")
    secreto = tokens.nuevo_secreto_totp()
    ejecutar(conn, "UPDATE usuario SET totp_secreto_cifrado = :s WHERE id = :id",
             s=tokens.cifrar_secreto(secreto), id=u["id"])
    uri = tokens.uri_totp(secreto, u["correo"])
    return {"secreto": secreto, "uri": uri, "qr": tokens.qr_svg_base64(uri)}


def activar_segundo_factor(conn: Connection, sesion: UsuarioActual, codigo: str, respuesta: Response) -> Resultado:
    u = _usuario_para_actualizar(conn, sesion.id)
    secreto = tokens.descifrar_secreto(u["totp_secreto_cifrado"] or "")
    if u["totp_activo"] or not secreto:
        return Resultado(ErrorNegocio(409, "Vuelve a generar el código QR.", "configurar_segundo_factor"))
    if not tokens.verificar_totp(secreto, codigo):
        return _intento_fallido(conn, u, "El código de doble factor no es correcto.")
    ejecutar(conn, "UPDATE usuario SET totp_activo = true, intentos_fallidos = 0 WHERE id = :id", id=u["id"])
    auditoria.registrar(conn, u["id"], "modificar", "usuario", u["id"], {"doble_factor": [False, True]})
    if sesion.segundo_factor_pendiente:
        cerrar_sesion(conn, sesion.sesion_id)
        crear_sesion(conn, u["id"], u["rol"], False, respuesta)
        auditoria.registrar(conn, u["id"], "ingresar", "usuario", u["id"], {"resultado": "exitoso",
                                                                            "doble_factor": True})
    return Resultado(datos={"rol": u["rol"]})


def desactivar_segundo_factor(conn: Connection, usuario: UsuarioActual, contrasena: str) -> Resultado:
    if usuario.rol == "administrador":
        return Resultado(ErrorNegocio(403, "El doble factor es obligatorio para el administrador.", "obligatorio"))
    u = _usuario_para_actualizar(conn, usuario.id)
    if not contrasenas.verificar(u["hash_contrasena"], contrasena):
        return _intento_fallido(conn, u, "La contraseña no es correcta.")
    ejecutar(conn, "UPDATE usuario SET totp_activo = false, totp_secreto_cifrado = NULL WHERE id = :id", id=u["id"])
    auditoria.registrar(conn, u["id"], "modificar", "usuario", u["id"], {"doble_factor": [True, False]})
    return Resultado()


def reautenticar(conn: Connection, usuario: UsuarioActual, contrasena: str, codigo: str | None) -> Resultado:
    u = _usuario_para_actualizar(conn, usuario.id)
    if bloqueo := _bloqueado(u):
        return Resultado(bloqueo)
    if not contrasenas.verificar(u["hash_contrasena"], contrasena):
        return _intento_fallido(conn, u, "La contraseña no es correcta.")
    if u["totp_activo"]:
        secreto = tokens.descifrar_secreto(u["totp_secreto_cifrado"] or "")
        if not secreto or not tokens.verificar_totp(secreto, codigo or ""):
            return _intento_fallido(conn, u, "El código de doble factor no es correcto.")
    ejecutar(conn, "UPDATE usuario SET intentos_fallidos = 0 WHERE id = :id", id=u["id"])
    ejecutar(conn, "UPDATE sesion SET autenticado_en = now() WHERE id = :s", s=usuario.sesion_id)
    auditoria.registrar(conn, u["id"], "ingresar", "usuario", u["id"], {"resultado": "reautenticacion"})
    return Resultado()


# --- Registro y recuperación ------------------------------------------------
def registrar(conn: Connection, datos: dict[str, Any]) -> None:
    """La cuenta queda «Pendiente» hasta que el administrador la valide (HU04, criterio 1)."""
    if not datos["acepta_tratamiento_datos"]:
        raise ErrorNegocio(422, "Debes aceptar el tratamiento de tus datos para gestionar reservas.",
                           "consentimiento")
    contrasenas.validar_politica(datos["contrasena"])
    if not valor(conn, "SELECT 1 FROM departamento WHERE id = :d", d=datos["departamento_id"]):
        raise ErrorNegocio(422, "Elige tu torre y departamento del listado.", "departamento")
    try:
        with conn.begin_nested():
            ejecutar(conn, """
                INSERT INTO usuario (departamento_id, nombre, correo, telefono, rol, tipo_residente, estado,
                                     hash_contrasena, consentimiento_en)
                VALUES (:dep, :nombre, :correo, :tel, 'residente', :tipo, 'pendiente', :hash, now())""",
                     dep=datos["departamento_id"], nombre=datos["nombre"].strip(), correo=datos["correo"].strip(),
                     tel=(datos.get("telefono") or "").strip() or None, tipo=datos["tipo_residente"],
                     hash=contrasenas.hashear(datos["contrasena"]))
    except DBAPIError as exc:
        # El mismo mensaje exista o no la cuenta: no se revela qué correos están registrados
        if error_postgres(exc)[1] == "usuario_correo_unico":
            return
        raise


def solicitar_recuperacion(conn: Connection, correo_: str) -> list[Correo]:
    u = fila(conn, "SELECT id, nombre, correo FROM usuario WHERE lower(correo) = lower(:c) AND estado = 'activo'",
             c=correo_.strip())
    if u is None:
        return []
    token = tokens.nuevo_token()
    ejecutar(conn, """INSERT INTO token_un_uso (token_hash, tipo, usuario_id, expira_en)
                      VALUES (:h, 'recuperacion', :u, now() + make_interval(mins => :m))""",
             h=tokens.hash_token(token), u=u["id"], m=config().minutos_enlace_recuperacion)
    return [correo.recuperar_contrasena(u["correo"], u["nombre"], token)]


def restablecer(conn: Connection, token: str, nueva: str) -> None:
    contrasenas.validar_politica(nueva)
    t = fila(conn, """UPDATE token_un_uso SET usado_en = now()
                       WHERE token_hash = :h AND tipo = 'recuperacion' AND usado_en IS NULL AND expira_en > now()
                      RETURNING usuario_id""", h=tokens.hash_token(token))
    if t is None:
        raise ErrorNegocio(410, "El enlace ya se usó o venció. Pide uno nuevo.", "enlace")
    ejecutar(conn, """UPDATE usuario SET hash_contrasena = :h, intentos_fallidos = 0, bloqueado_hasta = NULL
                       WHERE id = :id""", h=contrasenas.hashear(nueva), id=t["usuario_id"])
    cerrar_todas(conn, t["usuario_id"])


# --- Mis datos ---------------------------------------------------------------
def mis_datos(conn: Connection, usuario: UsuarioActual) -> dict[str, Any]:
    u = fila(conn, """
        SELECT u.id, u.nombre, u.correo, u.telefono, u.rol, u.tipo_residente, u.consentimiento_en,
               u.totp_activo, u.eliminacion_solicitada_en, d.torre, d.numero
          FROM usuario u LEFT JOIN departamento d ON d.id = u.departamento_id WHERE u.id = :id""", id=usuario.id)
    return u | {"autenticado_en": usuario.autenticado_en}  # type: ignore[operator]


def actualizar_mis_datos(conn: Connection, usuario: UsuarioActual, datos: dict[str, Any]) -> dict[str, Any]:
    try:
        with conn.begin_nested():
            ejecutar(conn, "UPDATE usuario SET nombre = :n, correo = :c, telefono = :t WHERE id = :id",
                     n=datos["nombre"].strip(), c=datos["correo"].strip(),
                     t=(datos.get("telefono") or "").strip() or None, id=usuario.id)
    except DBAPIError as exc:
        if error_postgres(exc)[1] == "usuario_correo_unico":
            raise ErrorNegocio(409, "Ese correo ya está registrado en otra cuenta.", "correo") from exc
        raise
    return mis_datos(conn, usuario)


def cambiar_contrasena(conn: Connection, usuario: UsuarioActual, actual: str, nueva: str) -> Resultado:
    u = _usuario_para_actualizar(conn, usuario.id)
    if not contrasenas.verificar(u["hash_contrasena"], actual):
        return _intento_fallido(conn, u, "La contraseña actual no es correcta.")
    contrasenas.validar_politica(nueva)
    ejecutar(conn, "UPDATE usuario SET hash_contrasena = :h, intentos_fallidos = 0 WHERE id = :id",
             h=contrasenas.hashear(nueva), id=usuario.id)
    cerrar_todas(conn, usuario.id)  # la sesión se invalida al cambiar la contraseña
    return Resultado()


def solicitar_eliminacion(conn: Connection, usuario: UsuarioActual) -> list[Correo]:
    ejecutar(conn, "UPDATE usuario SET eliminacion_solicitada_en = now() WHERE id = :id", id=usuario.id)
    return [correo.solicitud_eliminacion(repo.correos_administradores(conn), usuario.nombre)]
