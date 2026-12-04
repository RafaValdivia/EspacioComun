#!/bin/bash
# Crea el dueño del esquema (migraciones) y el rol de mínimo privilegio de la API.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v dueno_pw="$DB_DUENO_CONTRASENA" -v app_pw="$DB_APP_CONTRASENA" <<'SQL'
CREATE ROLE espaciocomun_owner LOGIN PASSWORD :'dueno_pw';
CREATE ROLE espaciocomun_app LOGIN PASSWORD :'app_pw';
ALTER DATABASE espaciocomun OWNER TO espaciocomun_owner;
ALTER SCHEMA public OWNER TO espaciocomun_owner;
GRANT espaciocomun_app TO espaciocomun_owner;
ALTER DATABASE espaciocomun SET timezone TO 'America/Santiago';
SQL
