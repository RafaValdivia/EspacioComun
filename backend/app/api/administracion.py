"""Endpoints del administrador y reportes (HU03, HU04, HU08). Matriz de permisos: tabla 32."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import Response

from ..config import config
from ..db import transaccion
from ..dominio.reglas import dia_local
from ..repositorios import espacios as repo_espacios
from ..seguridad.autorizacion import UsuarioActual, exigir_reautenticacion, requiere_rol
from ..servicios import administracion as svc
from ..servicios import correo, reportes
from . import esquemas as e

router = APIRouter()
admin = requiere_rol("administrador")


# --- Espacios y reglas (RF09) -------------------------------------------------
@router.post("/espacios", status_code=201)
def crear_espacio(datos: e.EspacioNuevo, usuario: UsuarioActual = Depends(admin)) -> dict[str, Any]:
    with transaccion() as conn:
        return svc.crear_espacio(conn, usuario, datos.espacio.model_dump(), datos.regla.model_dump())


@router.put("/espacios/{espacio_id}")
def editar_espacio(espacio_id: UUID, datos: e.EspacioDatos, usuario: UsuarioActual = Depends(admin)) -> dict:
    with transaccion() as conn:
        return svc.editar_espacio(conn, usuario, espacio_id, datos.model_dump())


@router.put("/espacios/{espacio_id}/reglas")
def cambiar_reglas(espacio_id: UUID, regla: e.ReglaNueva, usuario: UsuarioActual = Depends(admin)) -> dict:
    exigir_reautenticacion(usuario)
    with transaccion() as conn:
        nueva = svc.cambiar_reglas(conn, usuario, espacio_id, regla.model_dump())
    return {"mensaje": "Reglas guardadas. Se aplican solo a las reservas nuevas.", "regla": nueva}


# --- Bloqueos (RF10) ----------------------------------------------------------
@router.get("/bloqueos")
def bloqueos(espacio_id: UUID | None = None,
             _: UsuarioActual = Depends(requiere_rol("conserje", "administrador"))) -> list[dict[str, Any]]:
    desde = datetime.now(timezone.utc) - timedelta(days=1)
    with transaccion() as conn:
        return repo_espacios.bloqueos(conn, espacio_id, desde, desde + timedelta(days=400))


@router.post("/bloqueos", status_code=201)
def crear_bloqueo(datos: e.BloqueoNuevo, tareas: BackgroundTasks,
                  usuario: UsuarioActual = Depends(admin)) -> dict[str, Any]:
    with transaccion() as conn:
        resultado, correos = svc.crear_bloqueo(conn, usuario, datos.espacio_id, datos.inicio, datos.fin,
                                               datos.motivo)
    tareas.add_task(correo.enviar, correos)
    return resultado


@router.delete("/bloqueos/{bloqueo_id}", status_code=204)
def eliminar_bloqueo(bloqueo_id: UUID, usuario: UsuarioActual = Depends(admin)) -> Response:
    with transaccion() as conn:
        svc.eliminar_bloqueo(conn, usuario, bloqueo_id)
    return Response(status_code=204)


# --- Validación y desactivación de cuentas (RF01) ----------------------------
@router.get("/usuarios")
def usuarios(estado: Literal["pendiente", "activo"] = "pendiente",
             _: UsuarioActual = Depends(admin)) -> list[dict[str, Any]]:
    with transaccion() as conn:
        return svc.solicitudes(conn, estado)


@router.patch("/usuarios/{usuario_id}/validar")
def validar(usuario_id: UUID, datos: e.Validacion, tareas: BackgroundTasks,
            usuario: UsuarioActual = Depends(admin)) -> dict[str, str]:
    exigir_reautenticacion(usuario)
    with transaccion() as conn:
        correos = svc.validar(conn, usuario, usuario_id, datos.aprobar)
    tareas.add_task(correo.enviar, correos)
    return {"mensaje": "Cuenta activada y residente avisado por correo." if datos.aprobar
            else "Solicitud rechazada."}


@router.patch("/usuarios/{usuario_id}/desactivar")
def desactivar(usuario_id: UUID, usuario: UsuarioActual = Depends(admin)) -> dict[str, Any]:
    exigir_reautenticacion(usuario)
    with transaccion() as conn:
        return svc.desactivar(conn, usuario, usuario_id) | {
            "mensaje": "Cuenta desactivada: reservas futuras canceladas e historial anonimizado."}


# --- Auditoría y daños ----------------------------------------------------------
@router.get("/auditoria")
def auditoria(entidad: str | None = Query(default=None, max_length=40),
              limite: int = Query(default=100, ge=1, le=500),
              _: UsuarioActual = Depends(admin)) -> list[dict[str, Any]]:
    with transaccion() as conn:
        return svc.listar_auditoria(conn, entidad, limite)


@router.get("/danos")
def danos(desde: date | None = None, hasta: date | None = None,
          _: UsuarioActual = Depends(admin)) -> list[dict[str, Any]]:
    zona = config().zona
    hoy = datetime.now(zona).date()
    d, h = desde or hoy - timedelta(days=30), hasta or hoy
    with transaccion() as conn:
        return svc.danos(conn, dia_local(d, zona)[0], dia_local(h, zona)[1])


# --- Reportes (HU08): administrador y comité, datos agregados -------------------
@router.get("/reportes")
def reporte(desde: date, hasta: date, espacio_id: UUID | None = None,
            _: UsuarioActual = Depends(requiere_rol("administrador", "comite"))) -> dict[str, Any]:
    with transaccion() as conn:
        return reportes.reporte(conn, espacio_id, desde, hasta)


@router.get("/reportes/csv")
def reporte_csv(desde: date, hasta: date, espacio_id: UUID | None = None,
                usuario: UsuarioActual = Depends(requiere_rol("administrador", "comite"))) -> Response:
    exigir_reautenticacion(usuario)  # exportar reportes exige haber ingresado en los últimos 15 minutos
    with transaccion() as conn:
        datos = reportes.reporte(conn, espacio_id, desde, hasta)
    return Response(content=reportes.a_csv(datos), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="reporte_{desde}_{hasta}.csv"'})
