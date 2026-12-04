"""Ejecuta un archivo SQL de la carpeta db/ dentro de la transacción de la migración."""
from __future__ import annotations

import os
from pathlib import Path

from alembic import op

CARPETA = Path(os.environ.get("DB_SQL_DIR", Path(__file__).resolve().parents[2] / "db"))


def ejecutar_archivo(nombre: str) -> None:
    sql = (CARPETA / nombre).read_text(encoding="utf-8")
    dbapi = op.get_bind().connection.dbapi_connection
    with dbapi.cursor() as cur:  # sin parámetros: admite varias sentencias
        cur.execute(sql)
