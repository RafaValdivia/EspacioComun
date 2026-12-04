"""Auditoría: Auditoria.registrar(usuario, accion, entidad, detalle).

Cada acción administrativa queda con usuario, fecha, acción, entidad y el valor
anterior y nuevo de cada campo cambiado, sin datos sensibles (ECS-11, RNF03).
"""
from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from ..db import ejecutar

ACCIONES = {"crear", "modificar", "eliminar", "validar", "bloquear", "ingresar"}


def _json(valor: Any) -> Any:
    if isinstance(valor, (datetime, date, time)):
        return valor.isoformat()
    if isinstance(valor, UUID):
        return str(valor)
    return valor


def cambios(anterior: dict[str, Any], nuevo: dict[str, Any]) -> dict[str, list[Any]]:
    """Por cada campo cambiado: [valor anterior, valor nuevo]."""
    return {k: [_json(anterior.get(k)), _json(v)] for k, v in nuevo.items() if anterior.get(k) != v}


def registrar(conn: Connection, usuario_id: UUID, accion: str, entidad: str,
              entidad_id: UUID | None = None, detalle: dict[str, Any] | None = None) -> None:
    if accion not in ACCIONES:
        raise ValueError(f"Acción de auditoría no permitida: {accion}")
    ejecutar(conn, """
        INSERT INTO auditoria (usuario_id, accion, entidad, entidad_id, detalle)
        VALUES (:u, :a, :e, :eid, CAST(:d AS jsonb))""",
             u=usuario_id, a=accion, e=entidad, eid=entidad_id,
             d=json.dumps({k: _json(v) for k, v in (detalle or {}).items()}, ensure_ascii=False)
             if detalle is not None else None)
