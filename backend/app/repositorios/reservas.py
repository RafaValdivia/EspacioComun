"""Consultas de reservas, registros de uso y lista de espera (consultas parametrizadas)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from ..db import fila, filas, valor

_DETALLE = """
    SELECT r.id, r.codigo, r.espacio_id, e.nombre AS espacio, r.departamento_id,
           coalesce(d.torre || '-', '') || d.numero AS departamento,
           r.usuario_id, lower(r.periodo) AS inicio, upper(r.periodo) AS fin, r.estado, r.creada_por,
           r.creada_en, r.cancelada_en, r.recordatorio_enviado_en
      FROM reserva r
      JOIN espacio e ON e.id = r.espacio_id
      JOIN departamento d ON d.id = r.departamento_id"""


def ocupados(conn: Connection, espacio_id: UUID, desde: datetime, hasta: datetime) -> list[dict[str, Any]]:
    """Reservas confirmadas del espacio en el rango. Se filtra por espacio_id como parámetro y por
    estado = 'confirmada' para que PostgreSQL use el índice GiST de reserva_sin_solape (sección 3.8.6).
    Una reserva usada o con inasistencia ya terminó: su bloque está en el pasado."""
    return filas(conn, _DETALLE + """
         WHERE r.espacio_id = :e AND r.estado = 'confirmada'
           AND r.periodo && tstzrange(:d, :h, '[)')
         ORDER BY lower(r.periodo)""", e=espacio_id, d=desde, h=hasta)


def contar_semana(conn: Connection, departamento_id: UUID, espacio_id: UUID,
                  inicio_semana: datetime, fin_semana: datetime) -> int:
    return int(valor(conn, """
        SELECT count(*) FROM reserva
         WHERE departamento_id = :dep AND espacio_id = :e
           AND estado IN ('confirmada', 'usada', 'inasistencia')
           AND periodo && tstzrange(:i, :f, '[)')""",
                     dep=departamento_id, e=espacio_id, i=inicio_semana, f=fin_semana) or 0)


def obtener(conn: Connection, reserva_id: UUID, bloquear: bool = False) -> dict[str, Any] | None:
    return fila(conn, _DETALLE + " WHERE r.id = :id" + (" FOR UPDATE OF r" if bloquear else ""), id=reserva_id)


def insertar(conn: Connection, espacio_id: UUID, departamento_id: UUID, usuario_id: UUID,
             inicio: datetime, fin: datetime, creada_por: str) -> dict[str, Any]:
    return fila(conn, """
        INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
        VALUES (siguiente_codigo_reserva(), :e, :dep, :u, tstzrange(:i, :f, '[)'), :cp)
        RETURNING id, codigo, creada_en""",
                e=espacio_id, dep=departamento_id, u=usuario_id, i=inicio, f=fin, cp=creada_por)  # type: ignore


def del_departamento(conn: Connection, departamento_id: UUID) -> list[dict[str, Any]]:
    return filas(conn, _DETALLE + """
         WHERE r.departamento_id = :dep
         ORDER BY lower(r.periodo) DESC LIMIT 200""", dep=departamento_id)


def correos_departamento(conn: Connection, departamento_id: UUID) -> list[str]:
    """Correos de los residentes activos del departamento (la reserva queda a su nombre)."""
    return [f["correo"] for f in filas(conn, """
        SELECT correo FROM usuario WHERE departamento_id = :dep AND rol = 'residente' AND estado = 'activo'""",
                                        dep=departamento_id)]


def correos_administradores(conn: Connection) -> list[str]:
    return [f["correo"] for f in filas(conn,
                                        "SELECT correo FROM usuario WHERE rol = 'administrador' AND estado = 'activo'")]


def registro_uso(conn: Connection, reserva_id: UUID) -> dict[str, Any] | None:
    return fila(conn, """
        SELECT ru.*, u.nombre AS conserje FROM registro_uso ru JOIN usuario u ON u.id = ru.conserje_id
         WHERE ru.reserva_id = :r""", r=reserva_id)


def agenda(conn: Connection, desde: datetime, hasta: datetime) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT r.id, r.codigo, e.nombre AS espacio, coalesce(d.torre || '-', '') || d.numero AS departamento,
               lower(r.periodo) AS inicio, upper(r.periodo) AS fin, r.estado, r.creada_por,
               ru.entrega_en, ru.devolucion_en, ru.dano
          FROM reserva r
          JOIN espacio e ON e.id = r.espacio_id
          JOIN departamento d ON d.id = r.departamento_id
          LEFT JOIN registro_uso ru ON ru.reserva_id = r.id
         WHERE r.estado <> 'cancelada' AND r.periodo && tstzrange(:d, :h, '[)')
         ORDER BY lower(r.periodo), e.nombre""", d=desde, h=hasta)


def lista_espera_bloque(conn: Connection, espacio_id: UUID, inicio: datetime, fin: datetime) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT le.*, u.correo FROM lista_espera le JOIN usuario u ON u.id = le.usuario_id
         WHERE le.espacio_id = :e AND le.periodo = tstzrange(:i, :f, '[)')
         ORDER BY le.creada_en""", e=espacio_id, i=inicio, f=fin)
