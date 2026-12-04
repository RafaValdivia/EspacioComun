"""Versión 2.2: sesiones, enlaces de un solo uso, doble factor y lista de espera (db/schema_cambios_v2_2.sql)."""
from migraciones.sql import ejecutar_archivo

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    ejecutar_archivo("schema_cambios_v2_2.sql")


def downgrade() -> None:
    raise NotImplementedError
