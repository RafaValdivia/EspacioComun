"""Sesiones, anti-CSRF y autorización por rol (tablas 31 a 33, ECS-05 y ECS-06).

* Token de sesión en cookie HttpOnly, Secure y SameSite=Strict. Expira tras 30
  minutos sin actividad y se invalida en el servidor al cerrar sesión o al
  cambiar la contraseña. La sesión del conserje se cierra al cambiar de turno.
* Token anti-CSRF (cookie XSRF-TOKEN + cabecera X-XSRF-TOKEN) en toda operación
  que cambia datos.
* Cada endpoint declara sus roles con requiere_rol(); todo se deniega por defecto.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import Connection

from ..config import config
from ..db import ejecutar, fila, transaccion
from ..errores import ErrorNegocio, acceso_denegado, no_autorizado
from .tokens import hash_token, iguales, nuevo_token

COOKIE_SESION = "ec_sesion"
COOKIE_CSRF = "XSRF-TOKEN"
CABECERA_CSRF = "X-XSRF-TOKEN"
METODOS_QUE_CAMBIAN = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class UsuarioActual:
    id: UUID
    nombre: str
    correo: str
    rol: str
    departamento_id: UUID | None
    totp_activo: bool
    sesion_id: UUID
    autenticado_en: datetime
    segundo_factor_pendiente: bool

    def tiene_permiso(self, *roles: str) -> bool:
        """Usuario.tienePermiso(): resuelve la autorización por rol."""
        return self.rol in roles


def _expiracion_absoluta(rol: str, ahora: datetime) -> datetime | None:
    """El conserje sale al cambiar de turno; los demás, por inactividad."""
    if rol != "conserje":
        return None
    zona = config().zona
    local = ahora.astimezone(zona)
    candidatos = []
    for dias in (0, 1):
        dia = (local + timedelta(days=dias)).date()
        for t in config().turnos_conserjeria:
            momento = datetime.combine(dia, t, tzinfo=zona)
            if momento > local:
                candidatos.append(momento)
    return min(candidatos) if candidatos else None


def crear_sesion(conn: Connection, usuario_id: UUID, rol: str, segundo_factor_pendiente: bool,
                 respuesta: Response) -> None:
    token, csrf = nuevo_token(), nuevo_token()
    ahora = datetime.now(timezone.utc)
    if segundo_factor_pendiente:
        expira = ahora + timedelta(minutes=10)   # solo permite completar el doble factor
    else:
        expira = _expiracion_absoluta(rol, ahora)
    ejecutar(conn, """
        INSERT INTO sesion (token_hash, csrf_hash, usuario_id, segundo_factor_pendiente, expira_en)
        VALUES (:th, :ch, :u, :p, coalesce(CAST(:e AS timestamptz), 'infinity'))""",
             th=hash_token(token), ch=hash_token(csrf), u=usuario_id, p=segundo_factor_pendiente, e=expira)
    poner_cookies(respuesta, token, csrf)


def poner_cookies(respuesta: Response, token: str, csrf: str) -> None:
    c = config()
    respuesta.set_cookie(COOKIE_SESION, token, httponly=True, secure=c.cookie_segura, samesite="strict", path="/")
    respuesta.set_cookie(COOKIE_CSRF, csrf, httponly=False, secure=c.cookie_segura, samesite="strict", path="/")


def borrar_cookies(respuesta: Response) -> None:
    c = config()
    respuesta.delete_cookie(COOKIE_SESION, path="/", secure=c.cookie_segura, httponly=True, samesite="strict")
    respuesta.delete_cookie(COOKIE_CSRF, path="/", secure=c.cookie_segura, samesite="strict")


def cerrar_sesion(conn: Connection, sesion_id: UUID) -> None:
    ejecutar(conn, "UPDATE sesion SET cerrada_en = now() WHERE id = :s AND cerrada_en IS NULL", s=sesion_id)


def cerrar_todas(conn: Connection, usuario_id: UUID) -> None:
    ejecutar(conn, "UPDATE sesion SET cerrada_en = now() WHERE usuario_id = :u AND cerrada_en IS NULL", u=usuario_id)


def _leer_sesion(request: Request) -> UsuarioActual | None:
    token = request.cookies.get(COOKIE_SESION)
    if not token:
        return None
    with transaccion() as conn:
        f = fila(conn, """
            UPDATE sesion s SET ultima_actividad = now()
              FROM usuario u
             WHERE s.token_hash = :th AND s.cerrada_en IS NULL AND s.expira_en > now()
               AND s.ultima_actividad > now() - make_interval(mins => :inact)
               AND u.id = s.usuario_id AND u.estado = 'activo'
            RETURNING s.id AS sesion_id, s.csrf_hash, s.segundo_factor_pendiente, s.autenticado_en,
                      u.id, u.nombre, u.correo, u.rol, u.departamento_id, u.totp_activo""",
                  th=hash_token(token), inact=config().minutos_inactividad)
    if not f:
        return None
    if request.method in METODOS_QUE_CAMBIAN:
        enviado = request.headers.get(CABECERA_CSRF, "")
        if not enviado or not iguales(hash_token(enviado), f["csrf_hash"]):
            raise ErrorNegocio(403, "Solicitud rechazada: falta el token anti-CSRF.", "csrf")
    return UsuarioActual(id=f["id"], nombre=f["nombre"], correo=f["correo"], rol=f["rol"],
                         departamento_id=f["departamento_id"], totp_activo=f["totp_activo"],
                         sesion_id=f["sesion_id"], autenticado_en=f["autenticado_en"],
                         segundo_factor_pendiente=f["segundo_factor_pendiente"])


def sesion_en_curso(request: Request) -> UsuarioActual:
    """Sesión válida, aunque falte completar el doble factor (solo para /auth/segundo-factor)."""
    usuario = _leer_sesion(request)
    if usuario is None:
        raise no_autorizado("Tu sesión expiró. Vuelve a iniciar sesión.")
    return usuario


def usuario_actual(usuario: UsuarioActual = Depends(sesion_en_curso)) -> UsuarioActual:
    if usuario.segundo_factor_pendiente:
        raise ErrorNegocio(401, "Falta ingresar el código de doble factor.", "segundo_factor_pendiente")
    return usuario


def requiere_rol(*roles: str) -> Callable[..., UsuarioActual]:
    """Autorización explícita por rol (ECS-05). Todo se deniega por defecto."""
    def verificar(usuario: UsuarioActual = Depends(usuario_actual)) -> UsuarioActual:
        if not usuario.tiene_permiso(*roles):
            raise acceso_denegado()
        return usuario
    return verificar


def exigir_reautenticacion(usuario: UsuarioActual) -> None:
    """Cambiar reglas, validar cuentas o exportar reportes exige haber ingresado en los últimos 15 minutos."""
    limite = datetime.now(timezone.utc) - timedelta(minutes=config().minutos_reautenticacion)
    if usuario.autenticado_en < limite:
        raise ErrorNegocio(401, "Por seguridad, vuelve a ingresar tu contraseña para continuar.",
                           "reautenticacion_requerida")
