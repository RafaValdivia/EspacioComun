"""HU08 Reportes de uso e inasistencias (RF12): datos agregados por espacio, sin datos personales.

Incluye la comparación con el período anterior (cambio 5 de la tabla 25, postergado a HU08).
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from ..config import config
from ..db import fila, filas
from ..dominio.reglas import dia_local
from ..errores import ErrorNegocio



def _totales(conn: Connection, espacio_id: UUID | None, i: Any, f: Any) -> dict[str, Any]:
    t = fila(conn, """
        SELECT count(*) AS reservas,
               count(*) FILTER (WHERE r.estado = 'cancelada') AS cancelaciones,
               count(*) FILTER (WHERE r.estado = 'inasistencia') AS inasistencias,
               count(*) FILTER (WHERE r.estado = 'usada') AS usadas
          FROM reserva r WHERE lower(r.periodo) >= :i AND lower(r.periodo) < :f AND (CAST(:e AS uuid) IS NULL OR r.espacio_id = :e)""", i=i, f=f, e=espacio_id) or {}
    reservas = t.get("reservas", 0) or 0
    t["tasa_inasistencia"] = round(100 * (t.get("inasistencias", 0) or 0) / reservas) if reservas else 0
    return t


def reporte(conn: Connection, espacio_id: UUID | None, desde: date, hasta: date) -> dict[str, Any]:
    if hasta < desde:
        raise ErrorNegocio(422, "La fecha de término debe ser posterior a la de inicio.", "rango")
    if (hasta - desde).days > 366:
        raise ErrorNegocio(422, "El período puede tener como máximo 12 meses.", "rango")
    zona = config().zona
    i, f = dia_local(desde, zona)[0], dia_local(hasta, zona)[1]
    dias = (hasta - desde).days + 1
    i_ant = dia_local(desde - timedelta(days=dias), zona)[0]
    demanda = filas(conn, """
        SELECT to_char(lower(r.periodo) AT TIME ZONE :z, 'HH24:MI') || '–' ||
               to_char(upper(r.periodo) AT TIME ZONE :z, 'HH24:MI') AS franja, count(*) AS reservas
          FROM reserva r WHERE lower(r.periodo) >= :i AND lower(r.periodo) < :f AND (CAST(:e AS uuid) IS NULL OR r.espacio_id = :e)
         GROUP BY 1 ORDER BY 1""", i=i, f=f, e=espacio_id, z=str(zona))
    por_espacio = filas(conn, """
        SELECT e.id, e.nombre AS espacio,
               count(r.id) AS reservas,
               count(r.id) FILTER (WHERE r.estado = 'cancelada') AS cancelaciones,
               count(r.id) FILTER (WHERE r.estado = 'inasistencia') AS inasistencias
          FROM espacio e
          LEFT JOIN reserva r ON r.espacio_id = e.id AND lower(r.periodo) >= :i AND lower(r.periodo) < :f
         WHERE CAST(:e AS uuid) IS NULL OR e.id = :e
         GROUP BY e.id, e.nombre ORDER BY e.nombre""", i=i, f=f, e=espacio_id)
    return {"desde": desde, "hasta": hasta,
            "anterior": {"desde": desde - timedelta(days=dias), "hasta": desde - timedelta(days=1),
                         **_totales(conn, espacio_id, i_ant, i)},
            "totales": _totales(conn, espacio_id, i, f),
            "demanda": demanda, "por_espacio": por_espacio}


def _celda(valor: Any) -> str:
    texto = str(valor)
    # Evita la inyección de fórmulas al abrir el CSV en una planilla
    return "'" + texto if texto[:1] in ("=", "+", "-", "@") else texto


def a_csv(datos: dict[str, Any]) -> str:
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    w.writerow(["Reporte de uso EspacioComún", f"{datos['desde']} a {datos['hasta']}"])
    w.writerow([])
    w.writerow(["Espacio", "Reservas", "Cancelaciones", "Inasistencias"])
    for e in datos["por_espacio"]:
        w.writerow([_celda(e["espacio"]), e["reservas"], e["cancelaciones"], e["inasistencias"]])
    t = datos["totales"]
    w.writerow(["Total", t["reservas"], t["cancelaciones"], t["inasistencias"]])
    w.writerow(["Tasa de inasistencia (%)", t["tasa_inasistencia"]])
    w.writerow([])
    w.writerow(["Horario", "Reservas"])
    for d in datos["demanda"]:
        w.writerow([d["franja"], d["reservas"]])
    a = datos["anterior"]
    w.writerow([])
    w.writerow(["Período anterior", f"{a['desde']} a {a['hasta']}"])
    w.writerow(["Reservas", a["reservas"]])
    w.writerow(["Cancelaciones", a["cancelaciones"]])
    w.writerow(["Inasistencias", a["inasistencias"]])
    return "﻿" + salida.getvalue()
