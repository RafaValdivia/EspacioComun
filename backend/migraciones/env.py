"""Entorno de Alembic: ejecuta las migraciones con el dueño del esquema."""
from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool

url = os.environ.get("DATABASE_URL_MIGRACIONES")
if not url:
    raise RuntimeError("Falta DATABASE_URL_MIGRACIONES")

motor = create_engine(url, poolclass=pool.NullPool)
with motor.connect() as conexion:
    context.configure(connection=conexion, target_metadata=None, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
