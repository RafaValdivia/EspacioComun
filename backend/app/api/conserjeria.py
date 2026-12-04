"""/agenda, entrega, devolución y fotos de daños (HU06). Matriz de permisos: tabla 32."""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from fastapi.responses import Response

from ..config import config
from ..db import transaccion
from ..errores import ErrorNegocio
from ..seguridad.autorizacion import UsuarioActual, requiere_rol
from ..servicios import conserjeria as svc
from ..servicios import correo
from ..servicios.almacenamiento import AlmacenamientoLocal, almacenamiento
from . import esquemas as e

router = APIRouter()
conserje = requiere_rol("conserje")


@router.get("/agenda")
def agenda(fecha: date, _: UsuarioActual = Depends(conserje)) -> list[dict[str, Any]]:
    with transaccion() as conn:
        return svc.agenda(conn, fecha)


@router.post("/reservas/{reserva_id}/entrega")
def entrega(reserva_id: UUID, usuario: UsuarioActual = Depends(conserje)) -> dict[str, Any]:
    with transaccion() as conn:
        return svc.registrar_entrega(conn, usuario, reserva_id)


@router.post("/reservas/{reserva_id}/fotos", status_code=201)
async def subir_foto(reserva_id: UUID, foto: UploadFile = File(...),
                     usuario: UsuarioActual = Depends(conserje)) -> dict[str, str]:
    datos = await foto.read(config().bytes_maximos_foto + 1)
    if len(datos) > config().bytes_maximos_foto:
        raise ErrorNegocio(422, "La foto supera el máximo de 2 MB.", "foto_grande")
    with transaccion() as conn:
        return {"clave": svc.subir_foto(conn, usuario, reserva_id, datos)}


@router.post("/reservas/{reserva_id}/devolucion")
def devolucion(reserva_id: UUID, datos: e.Devolucion, tareas: BackgroundTasks,
               usuario: UsuarioActual = Depends(conserje)) -> dict[str, Any]:
    try:
        with transaccion() as conn:
            resultado, correos = svc.registrar_devolucion(conn, usuario, reserva_id, datos.dano,
                                                          datos.dano_detalle, datos.foto_clave)
    except Exception:
        # Compensación: si la base rechaza el registro, se borra la foto recién subida (sección 3.6.3)
        if datos.foto_clave:
            almacenamiento().borrar(datos.foto_clave)
        raise
    tareas.add_task(correo.enviar, correos)
    return resultado


@router.get("/reservas/{reserva_id}/registro")
def ver_registro(reserva_id: UUID,
                 _: UsuarioActual = Depends(requiere_rol("conserje", "administrador"))) -> dict[str, Any]:
    with transaccion() as conn:
        return svc.ver_registro(conn, reserva_id)


@router.get("/reservas/{reserva_id}/fotos/{clave:path}")
def url_foto(reserva_id: UUID, clave: str,
             _: UsuarioActual = Depends(requiere_rol("conserje", "administrador"))) -> dict[str, Any]:
    """Entrega una URL firmada de lectura que vence en 10 minutos."""
    with transaccion() as conn:
        return svc.url_foto(conn, reserva_id, clave)


@router.get("/archivos/{clave:path}")
def archivo(clave: str, exp: int, firma: str) -> Response:
    """Solo para el almacenamiento local: sirve la foto si la URL firmada es válida y no venció."""
    alm = almacenamiento()
    if not isinstance(alm, AlmacenamientoLocal):
        raise ErrorNegocio(404, "No encontrado.", "no_encontrado")
    datos, tipo = alm.leer(clave, exp, firma)
    return Response(content=datos, media_type=tipo, headers={"Cache-Control": "private, max-age=600"})
