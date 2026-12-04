"""Esquema versión 2 (db/schema.sql)."""
from migraciones.sql import ejecutar_archivo

revision = "0001"
down_revision = None


def upgrade() -> None:
    ejecutar_archivo("schema.sql")


def downgrade() -> None:
    raise NotImplementedError("El esquema inicial no se revierte")
