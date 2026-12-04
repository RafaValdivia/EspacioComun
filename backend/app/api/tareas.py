"""/tareas: el planificador de tareas del proveedor de nube llama a la API (tabla 17).

Se protege con un token compartido en la cabecera X-Token-Tareas.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header

from ..config import config
from ..db import transaccion
from ..errores import ErrorNegocio
from ..seguridad.tokens import iguales
from ..servicios import correo
from ..servicios import tareas as svc

router = APIRouter(prefix="/tareas")


def _verificar(token: str | None) -> None:
    if not token or not iguales(token, config().token_tareas):
        raise ErrorNegocio(403, "Acceso denegado (403).", "acceso_denegado")


@router.post("/recordatorios")
def recordatorios(tareas: BackgroundTasks, x_token_tareas: str | None = Header(default=None)) -> dict[str, Any]:
    _verificar(x_token_tareas)
    with transaccion() as conn:
        correos = svc.recordatorios(conn)
    tareas.add_task(correo.enviar, correos)
    return {"recordatorios": len(correos)}


@router.post("/inasistencias")
def inasistencias(x_token_tareas: str | None = Header(default=None)) -> dict[str, Any]:
    _verificar(x_token_tareas)
    with transaccion() as conn:
        return {"inasistencias": svc.inasistencias(conn)}


@router.post("/lista-espera")
def lista_espera(tareas: BackgroundTasks, x_token_tareas: str | None = Header(default=None)) -> dict[str, Any]:
    _verificar(x_token_tareas)
    with transaccion() as conn:
        correos = svc.lista_espera(conn)
    tareas.add_task(correo.enviar, correos)
    return {"avisos": len(correos)}


@router.post("/fotos-huerfanas")
def fotos_huerfanas(x_token_tareas: str | None = Header(default=None)) -> dict[str, Any]:
    _verificar(x_token_tareas)
    with transaccion() as conn:
        return {"eliminadas": svc.fotos_huerfanas(conn)}
