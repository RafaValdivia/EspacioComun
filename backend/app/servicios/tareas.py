"""Tareas programadas que el planificador del proveedor de nube llama por la API.

* Recordatorios 24 horas antes (HU07): cada 15 minutos.
* Inasistencias al cierre de cada bloque (HU05, criterio 3).
* Plazos de 2 horas de la lista de espera (HU09).
* Fotos huérfanas: cada noche se eliminan las fotos sin registro después de 24 horas.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import Connection

from ..db import filas
from ..repositorios import reservas as repo
from . import correo
from .almacenamiento import almacenamiento
from .correo import Correo
from .reservas import cache, notificar_lista_espera, token_cancelacion


def recordatorios(conn: Connection) -> list[Correo]:
    """Reservas confirmadas que comienzan en 24 horas o menos y que se crearon con 24 horas o más
    de anticipación (si se creó con menos, solo se envió la confirmación). Nunca a canceladas."""
    pendientes = filas(conn, """
        UPDATE reserva r SET recordatorio_enviado_en = now()
         WHERE r.estado = 'confirmada' AND r.recordatorio_enviado_en IS NULL
           AND lower(r.periodo) > now() AND lower(r.periodo) <= now() + interval '24 hours'
           AND r.creada_en <= lower(r.periodo) - interval '24 hours'
        RETURNING r.id""")
    correos: list[Correo] = []
    for p in pendientes:
        r = repo.obtener(conn, p["id"])
        if r is None:
            continue
        destinatarios = repo.correos_departamento(conn, r["departamento_id"]) if r["creada_por"] == "conserje" \
            else [x["correo"] for x in filas(conn, "SELECT correo FROM usuario WHERE id = :u AND estado = 'activo'",
                                              u=r["usuario_id"])]
        token = token_cancelacion(conn, r["id"], r["usuario_id"], r["inicio"])
        correos.append(correo.recordatorio(destinatarios, r["codigo"], r["espacio"], r["inicio"], r["fin"], token))
    return correos


def inasistencias(conn: Connection) -> int:
    """Reserva.marcarInasistencia(): el bloque terminó sin registro de entrega."""
    marcadas = filas(conn, """
        UPDATE reserva r SET estado = 'inasistencia'
         WHERE r.estado = 'confirmada' AND upper(r.periodo) <= now()
           AND NOT EXISTS (SELECT 1 FROM registro_uso u WHERE u.reserva_id = r.id AND u.entrega_en IS NOT NULL)
        RETURNING r.espacio_id""")
    for m in marcadas:
        cache.invalidar(m["espacio_id"])
    return len(marcadas)


def lista_espera(conn: Connection) -> list[Correo]:
    filas(conn, """UPDATE lista_espera SET estado = 'vencida'
                    WHERE estado IN ('en_espera', 'notificada') AND lower(periodo) <= now() RETURNING id""")
    vencidas = filas(conn, """
        UPDATE lista_espera SET estado = 'vencida'
         WHERE estado = 'notificada' AND plazo_hasta < now()
        RETURNING espacio_id, lower(periodo) AS inicio, upper(periodo) AS fin""")
    correos: list[Correo] = []
    for v in vencidas:
        # Sin confirmación en el plazo: se avisa a la siguiente persona de la lista
        correos += notificar_lista_espera(conn, v["espacio_id"], v["inicio"], v["fin"])
    return correos


def fotos_huerfanas(conn: Connection) -> int:
    limite = datetime.now(timezone.utc) - timedelta(hours=24)
    guardadas = {f["foto_clave"] for f in filas(conn,
                                                  "SELECT foto_clave FROM registro_uso WHERE foto_clave IS NOT NULL")}
    eliminadas = 0
    for clave, creado in almacenamiento().listar("danos/"):
        if clave not in guardadas and creado < limite:
            almacenamiento().borrar(clave)
            eliminadas += 1
    return eliminadas
