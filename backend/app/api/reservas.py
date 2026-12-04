"""/espacios, /reservas y /lista-espera (HU01, HU02, HU05, HU07, HU09). Matriz de permisos: tabla 32."""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends

from ..db import transaccion
from ..errores import ErrorNegocio, no_encontrado
from ..repositorios import espacios as repo_espacios
from ..seguridad.autorizacion import UsuarioActual, requiere_rol
from ..servicios import correo
from ..servicios import reservas as svc
from . import esquemas as e

router = APIRouter()
residente = requiere_rol("residente")


@router.get("/espacios")
def espacios(usuario: UsuarioActual = Depends(requiere_rol("residente", "conserje", "administrador"))) -> list:
    with transaccion() as conn:
        return repo_espacios.listar(conn, solo_activos=usuario.rol != "administrador")


@router.get("/espacios/{espacio_id}/disponibilidad")
def disponibilidad(espacio_id: UUID, desde: date, hasta: date | None = None,
                   usuario: UsuarioActual = Depends(requiere_rol("residente", "conserje", "administrador"))) -> dict:
    with transaccion() as conn:
        return svc.disponibilidad(conn, usuario, espacio_id, desde, hasta or desde)


@router.get("/espacios/{espacio_id}/reglas")
def reglas(espacio_id: UUID,
           _: UsuarioActual = Depends(requiere_rol("residente", "conserje", "administrador"))) -> dict[str, Any]:
    with transaccion() as conn:
        regla = repo_espacios.regla_vigente(conn, espacio_id)
    if regla is None:
        raise no_encontrado("La regla del espacio")
    return svc.regla_publica(regla)


@router.post("/reservas", status_code=201)
def reservar(datos: e.ReservaNueva, tareas: BackgroundTasks,
             usuario: UsuarioActual = Depends(requiere_rol("residente", "conserje"))) -> dict[str, Any]:
    with transaccion() as conn:
        reserva, correos = svc.reservar(conn, usuario, datos.espacio_id, datos.inicio, datos.departamento_id)
    tareas.add_task(correo.enviar, correos)  # el correo se envía en segundo plano
    return reserva


@router.get("/reservas/mias")
def mis_reservas(usuario: UsuarioActual = Depends(residente)) -> list[dict[str, Any]]:
    with transaccion() as conn:
        return svc.mis_reservas(conn, usuario)


@router.patch("/reservas/{reserva_id}/cancelar")
def cancelar(reserva_id: UUID, tareas: BackgroundTasks, usuario: UsuarioActual = Depends(residente)) -> dict:
    with transaccion() as conn:
        reserva, correos = svc.cancelar(conn, usuario, reserva_id)
    tareas.add_task(correo.enviar, correos)
    return {"id": reserva["id"], "codigo": reserva["codigo"], "estado": "cancelada",
            "mensaje": f"Reserva {reserva['codigo']} cancelada. El bloque quedó libre y te enviamos un correo."}


@router.post("/reservas/enlace")
def abrir_enlace(datos: e.EnlaceCancelacion, usuario: UsuarioActual = Depends(residente)) -> dict[str, Any]:
    with transaccion() as conn:
        return svc.abrir_enlace_cancelacion(conn, usuario, datos.token)


# --- HU09: lista de espera ----------------------------------------------------
@router.post("/lista-espera", status_code=201)
def anotarse(datos: e.ListaEsperaNueva, usuario: UsuarioActual = Depends(residente)) -> dict[str, Any]:
    with transaccion() as conn:
        return svc.anotarse_lista_espera(conn, usuario, datos.espacio_id, datos.inicio)


@router.get("/lista-espera/mias")
def mi_lista_espera(usuario: UsuarioActual = Depends(residente)) -> list[dict[str, Any]]:
    with transaccion() as conn:
        return svc.mi_lista_espera(conn, usuario)


@router.post("/lista-espera/{entrada_id}/confirmar", status_code=201)
def confirmar_lista_espera(entrada_id: UUID, tareas: BackgroundTasks,
                           usuario: UsuarioActual = Depends(residente)) -> dict[str, Any]:
    try:
        with transaccion() as conn:
            reserva, correos = svc.confirmar_lista_espera(conn, usuario, entrada_id)
    except ErrorNegocio as exc:
        if exc.codigo == "bloque_tomado":
            with transaccion() as conn:
                svc.marcar_vencida(conn, entrada_id)
        raise
    tareas.add_task(correo.enviar, correos)
    return reserva
