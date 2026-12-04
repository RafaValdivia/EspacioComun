"""/auth y /usuarios/yo: registro, inicio de sesión, doble factor, recuperación y «Mis datos»."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from ..db import filas, transaccion
from ..seguridad.autorizacion import (COOKIE_SESION, UsuarioActual, borrar_cookies, sesion_en_curso,
                                      usuario_actual)
from ..seguridad.tokens import hash_token
from ..servicios import correo, cuentas
from ..servicios.cuentas import Resultado
from . import esquemas as e

router = APIRouter()
MENSAJE_RECUPERACION = ("Si el correo corresponde a una cuenta activa, te enviamos un enlace para crear una "
                        "nueva contraseña. Revisa tu bandeja de entrada.")
MENSAJE_REGISTRO = ("Recibimos tu solicitud. Tu cuenta quedará pendiente hasta que la administración valide tu "
                    "departamento. Te avisaremos por correo.")


def resolver(resultado: Resultado, tareas: BackgroundTasks) -> dict[str, Any]:
    """Los cambios ya se confirmaron (por ejemplo, el contador de intentos); luego se informa el error.
    Si hay error, la respuesta no ejecuta tareas en segundo plano: los avisos se envían de inmediato."""
    if resultado.error:
        if resultado.correos:
            correo.enviar(resultado.correos)
        raise resultado.error
    if resultado.correos:
        tareas.add_task(correo.enviar, resultado.correos)
    return resultado.datos


@router.post("/auth/login")
def login(datos: e.Ingreso, respuesta: Response, tareas: BackgroundTasks) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.ingresar(conn, datos.correo, datos.contrasena, respuesta)
    return resolver(r, tareas)


@router.post("/auth/segundo-factor")
def segundo_factor(datos: e.Codigo, respuesta: Response, tareas: BackgroundTasks,
                   sesion: UsuarioActual = Depends(sesion_en_curso)) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.verificar_segundo_factor(conn, sesion, datos.codigo, respuesta)
    return resolver(r, tareas)


@router.post("/auth/segundo-factor/configuracion")
def configurar_segundo_factor(sesion: UsuarioActual = Depends(sesion_en_curso)) -> dict[str, Any]:
    with transaccion() as conn:
        return cuentas.configurar_segundo_factor(conn, sesion)


@router.post("/auth/segundo-factor/activar")
def activar_segundo_factor(datos: e.Codigo, respuesta: Response, tareas: BackgroundTasks,
                           sesion: UsuarioActual = Depends(sesion_en_curso)) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.activar_segundo_factor(conn, sesion, datos.codigo, respuesta)
    return resolver(r, tareas)


@router.post("/auth/reautenticar")
def reautenticar(datos: e.Reautenticacion, tareas: BackgroundTasks,
                 usuario: UsuarioActual = Depends(usuario_actual)) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.reautenticar(conn, usuario, datos.contrasena, datos.codigo)
    return resolver(r, tareas) | {"mensaje": "Identidad confirmada."}


@router.post("/auth/logout")
def logout(request: Request, respuesta: Response) -> dict[str, str]:
    token = request.cookies.get(COOKIE_SESION)
    if token:
        with transaccion() as conn:
            filas(conn, "UPDATE sesion SET cerrada_en = now() WHERE token_hash = :h AND cerrada_en IS NULL "
                        "RETURNING id", h=hash_token(token))
    borrar_cookies(respuesta)
    return {"mensaje": "Sesión cerrada."}


@router.post("/auth/registro", status_code=202)
def registro(datos: e.Registro) -> dict[str, str]:
    with transaccion() as conn:
        cuentas.registrar(conn, datos.model_dump())
    return {"mensaje": MENSAJE_REGISTRO}


@router.get("/auth/departamentos")
def departamentos() -> list[dict[str, Any]]:
    """Listado de departamentos que entrega la administración (para elegir torre y departamento)."""
    with transaccion() as conn:
        return filas(conn, "SELECT id, torre, numero FROM departamento ORDER BY torre NULLS FIRST, "
                           "length(numero), numero")


@router.post("/auth/recuperar", status_code=202)
def recuperar(datos: e.Recuperacion, tareas: BackgroundTasks) -> dict[str, str]:
    with transaccion() as conn:
        correos = cuentas.solicitar_recuperacion(conn, datos.correo)
    tareas.add_task(correo.enviar, correos)
    return {"mensaje": MENSAJE_RECUPERACION}  # el mismo mensaje exista o no la cuenta


@router.post("/auth/restablecer")
def restablecer(datos: e.Restablecer) -> dict[str, str]:
    with transaccion() as conn:
        cuentas.restablecer(conn, datos.token, datos.contrasena)
    return {"mensaje": "Tu contraseña se actualizó. Ya puedes iniciar sesión."}


# --- Mis datos (todos los roles) ---------------------------------------------
@router.get("/usuarios/yo")
def yo(usuario: UsuarioActual = Depends(usuario_actual)) -> dict[str, Any]:
    with transaccion() as conn:
        return cuentas.mis_datos(conn, usuario)


@router.patch("/usuarios/yo")
def actualizar_yo(datos: e.MisDatos, usuario: UsuarioActual = Depends(usuario_actual)) -> dict[str, Any]:
    with transaccion() as conn:
        return cuentas.actualizar_mis_datos(conn, usuario, datos.model_dump())


@router.post("/usuarios/yo/contrasena")
def cambiar_contrasena(datos: e.CambioContrasena, respuesta: Response, tareas: BackgroundTasks,
                       usuario: UsuarioActual = Depends(usuario_actual)) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.cambiar_contrasena(conn, usuario, datos.actual, datos.nueva)
    resolver(r, tareas)
    borrar_cookies(respuesta)
    return {"mensaje": "Contraseña actualizada. Vuelve a iniciar sesión."}


@router.post("/usuarios/yo/solicitar-eliminacion")
def solicitar_eliminacion(tareas: BackgroundTasks, usuario: UsuarioActual = Depends(usuario_actual)) -> dict:
    with transaccion() as conn:
        correos = cuentas.solicitar_eliminacion(conn, usuario)
    tareas.add_task(correo.enviar, correos)
    return {"mensaje": "Enviamos tu solicitud a la administración. Te avisaremos cuando se elimine tu cuenta."}


@router.post("/usuarios/yo/segundo-factor/desactivar")
def desactivar_segundo_factor(datos: e.ConfirmarContrasena, tareas: BackgroundTasks,
                              usuario: UsuarioActual = Depends(usuario_actual)) -> dict[str, Any]:
    with transaccion() as conn:
        r = cuentas.desactivar_segundo_factor(conn, usuario, datos.contrasena)
    return resolver(r, tareas) | {"mensaje": "Doble factor desactivado."}
