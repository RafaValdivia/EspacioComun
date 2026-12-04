"""Consultas de espacios, reglas de uso y bloqueos (consultas parametrizadas)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from ..db import fila, filas, valor
from ..dominio.reglas import ReglaEspacio

CAMPOS_REGLA = ("hora_inicio", "hora_fin", "duracion_bloque_min", "anticipacion_min_horas",
                "anticipacion_max_dias", "max_reservas_semana", "plazo_cancelacion_horas")

_REGLA_VIGENTE = """
    SELECT r.* FROM regla_espacio r
     WHERE r.espacio_id = :e AND r.vigente_desde <= coalesce(CAST(:en AS timestamptz), now())
     ORDER BY r.vigente_desde DESC LIMIT 1"""


def a_regla(r: dict[str, Any]) -> ReglaEspacio:
    return ReglaEspacio(**{k: r[k] for k in CAMPOS_REGLA})


def listar(conn: Connection, solo_activos: bool) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT e.id, e.nombre, e.tipo, e.capacidad, e.descripcion, e.foto_url, e.activo,
               r.hora_inicio, r.hora_fin, r.duracion_bloque_min, r.anticipacion_min_horas,
               r.anticipacion_max_dias, r.max_reservas_semana, r.plazo_cancelacion_horas, r.vigente_desde
          FROM espacio e
          LEFT JOIN LATERAL (
               SELECT * FROM regla_espacio x WHERE x.espacio_id = e.id AND x.vigente_desde <= now()
                ORDER BY x.vigente_desde DESC LIMIT 1) r ON true
         WHERE e.activo OR NOT :solo
         ORDER BY e.nombre""", solo=solo_activos)


def obtener(conn: Connection, espacio_id: UUID) -> dict[str, Any] | None:
    return fila(conn, "SELECT * FROM espacio WHERE id = :e", e=espacio_id)


def regla_vigente(conn: Connection, espacio_id: UUID, en: datetime | None = None) -> dict[str, Any] | None:
    """Espacio.reglaVigente(fecha): la última regla con vigente_desde anterior o igual a la fecha."""
    return fila(conn, _REGLA_VIGENTE, e=espacio_id, en=en)


def insertar_regla(conn: Connection, espacio_id: UUID, datos: dict[str, Any]) -> dict[str, Any]:
    return fila(conn, """
        INSERT INTO regla_espacio (espacio_id, hora_inicio, hora_fin, duracion_bloque_min, anticipacion_min_horas,
                                   anticipacion_max_dias, max_reservas_semana, plazo_cancelacion_horas, vigente_desde)
        VALUES (:e, :hora_inicio, :hora_fin, :duracion_bloque_min, :anticipacion_min_horas,
                :anticipacion_max_dias, :max_reservas_semana, :plazo_cancelacion_horas, clock_timestamp())
        RETURNING *""", e=espacio_id, **datos)  # type: ignore[return-value]


def bloqueos(conn: Connection, espacio_id: UUID | None, desde: datetime, hasta: datetime) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT b.id, b.espacio_id, e.nombre AS espacio, lower(b.periodo) AS inicio, upper(b.periodo) AS fin, b.motivo
          FROM bloqueo b JOIN espacio e ON e.id = b.espacio_id
         WHERE (CAST(:e AS uuid) IS NULL OR b.espacio_id = :e)
           AND b.periodo && tstzrange(:d, :h, '[)')
         ORDER BY lower(b.periodo)""", e=espacio_id, d=desde, h=hasta)


def existe(conn: Connection, espacio_id: UUID) -> bool:
    return bool(valor(conn, "SELECT 1 FROM espacio WHERE id = :e", e=espacio_id))
