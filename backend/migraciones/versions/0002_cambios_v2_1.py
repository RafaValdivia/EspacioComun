"""Versión 2.1: clave de foto, bloqueos y zona horaria (db/schema_cambios_v2_1.sql)."""
from migraciones.sql import ejecutar_archivo

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    ejecutar_archivo("schema_cambios_v2_1.sql")


def downgrade() -> None:
    raise NotImplementedError
