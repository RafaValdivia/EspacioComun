"""Errores de negocio con mensaje para el usuario y gestión de errores sin trazas (ECS-07)."""
from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("espaciocomun")


class ErrorNegocio(Exception):
    """Error esperado: se muestra al usuario con un mensaje claro."""

    def __init__(self, estado: int, mensaje: str, codigo: str = "error", **extra: Any) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje
        self.codigo = codigo
        self.extra = extra


def no_autorizado(mensaje: str = "Debes iniciar sesión.") -> ErrorNegocio:
    return ErrorNegocio(401, mensaje, "no_autenticado")


def acceso_denegado() -> ErrorNegocio:
    return ErrorNegocio(403, "Acceso denegado (403).", "acceso_denegado")


def no_encontrado(que: str = "El recurso") -> ErrorNegocio:
    return ErrorNegocio(404, f"{que} no existe.", "no_encontrado")


_MENSAJES = {
    "missing": "Este dato es obligatorio.",
    "string_too_short": "Debe tener al menos {min_length} caracteres.",
    "string_too_long": "Debe tener como máximo {max_length} caracteres.",
    "greater_than_equal": "Debe ser mayor o igual a {ge}.",
    "less_than_equal": "Debe ser menor o igual a {le}.",
    "greater_than": "Debe ser mayor que {gt}.",
    "less_than": "Debe ser menor que {lt}.",
    "int_parsing": "Debe ser un número entero.",
    "uuid_parsing": "Identificador inválido.",
    "datetime_parsing": "Fecha y hora inválidas.",
    "datetime_from_date_parsing": "Fecha y hora inválidas.",
    "date_from_datetime_parsing": "Fecha inválida.",
    "date_parsing": "Fecha inválida.",
    "time_parsing": "Hora inválida.",
    "literal_error": "Valor no permitido.",
    "enum": "Valor no permitido.",
    "value_error": "{msg}",
    "bool_parsing": "Debe ser sí o no.",
    "string_pattern_mismatch": "Formato inválido.",
}


def _mensaje(err: dict[str, Any]) -> str:
    plantilla = _MENSAJES.get(err.get("type", ""), "Dato inválido.")
    ctx = dict(err.get("ctx") or {})
    msg = str(err.get("msg", ""))
    ctx["msg"] = msg.removeprefix("Value error, ")
    try:
        return plantilla.format(**ctx)
    except (KeyError, IndexError):
        return "Dato inválido."


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorNegocio)
    async def _negocio(_: Request, exc: ErrorNegocio) -> JSONResponse:
        return JSONResponse(status_code=exc.estado,
                            content=jsonable_encoder({"mensaje": exc.mensaje, "codigo": exc.codigo, **exc.extra}))

    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, exc: RequestValidationError) -> JSONResponse:
        errores = [{"campo": ".".join(str(p) for p in e.get("loc", [])[1:]) or "solicitud",
                    "mensaje": _mensaje(e)} for e in exc.errors()]
        primero = errores[0]["mensaje"] if errores else "Datos inválidos."
        return JSONResponse(status_code=422, content={
            "mensaje": f"Revisa los datos: {primero}", "codigo": "datos_invalidos", "errores": errores})

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        mensajes = {404: "No encontrado.", 405: "Método no permitido.", 403: "Acceso denegado (403)."}
        return JSONResponse(status_code=exc.status_code,
                            content={"mensaje": mensajes.get(exc.status_code, "Solicitud inválida."),
                                     "codigo": "http"})

    @app.exception_handler(Exception)
    async def _general(request: Request, exc: Exception) -> JSONResponse:
        # El usuario ve un mensaje general con código de seguimiento; el detalle
        # queda solo en el registro del servidor (ECS-07, A10: falla de forma cerrada).
        codigo = uuid4().hex[:8]
        logger.exception("Error %s en %s", codigo, request.url.path)
        return JSONResponse(status_code=500, content={
            "mensaje": "Ocurrió un error. Código de seguimiento: " + codigo, "codigo": "error_interno"})
