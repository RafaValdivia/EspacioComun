-- =====================================================================
-- EspacioComún · Esquema de base de datos, versión 2 (PostgreSQL 16)
-- Informe Unidad 2, sección 3.6 (tablas 26 y 27, figura 17) y
-- diccionario de datos de la Unidad 1 (Anexo B, tabla 29).
-- Los cambios de la versión 2.1 están en schema_cambios_v2_1.sql.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- ---------------------------------------------------------------------
-- departamento: listado que entrega la administración (supuesto 3.1.3)
-- ---------------------------------------------------------------------
CREATE TABLE departamento (
  id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  torre   varchar(5),
  numero  varchar(10) NOT NULL CHECK (length(trim(numero)) > 0),
  CONSTRAINT departamento_torre_numero_unico UNIQUE NULLS NOT DISTINCT (torre, numero)
);

-- ---------------------------------------------------------------------
-- usuario
-- ---------------------------------------------------------------------
CREATE TABLE usuario (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  departamento_id    uuid REFERENCES departamento(id) ON DELETE RESTRICT,
  nombre             varchar(100) NOT NULL CHECK (length(trim(nombre)) > 0),
  correo             varchar(120) NOT NULL CHECK (correo ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
  telefono           varchar(15),
  rol                text NOT NULL CHECK (rol IN ('residente','conserje','administrador','comite')),
  tipo_residente     text CHECK (tipo_residente IN ('propietario','arrendatario')),
  estado             text NOT NULL DEFAULT 'pendiente'
                     CHECK (estado IN ('pendiente','activo','bloqueado')),
  hash_contrasena    text NOT NULL CHECK (hash_contrasena LIKE '$argon2id$%'),
  intentos_fallidos  integer NOT NULL DEFAULT 0 CHECK (intentos_fallidos >= 0),
  bloqueado_hasta    timestamptz,
  consentimiento_en  timestamptz NOT NULL,
  -- Solo los residentes tienen departamento y tipo (tabla 26)
  CONSTRAINT usuario_residente_con_departamento CHECK (
    (rol = 'residente' AND departamento_id IS NOT NULL AND tipo_residente IS NOT NULL)
    OR
    (rol <> 'residente' AND departamento_id IS NULL AND tipo_residente IS NULL)
  )
);
-- Correo único sin distinguir mayúsculas
CREATE UNIQUE INDEX usuario_correo_unico ON usuario (lower(correo));

-- ---------------------------------------------------------------------
-- espacio
-- ---------------------------------------------------------------------
CREATE TABLE espacio (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  nombre       varchar(60) NOT NULL UNIQUE CHECK (length(trim(nombre)) > 0),
  tipo         text NOT NULL CHECK (tipo IN ('cancha','quincho','sala','piscina','azotea')),
  capacidad    integer NOT NULL CHECK (capacidad BETWEEN 1 AND 200),
  descripcion  varchar(500),
  foto_url     text CHECK (foto_url IS NULL OR foto_url LIKE 'https://%'),
  activo       boolean NOT NULL DEFAULT true
);

-- ---------------------------------------------------------------------
-- regla_espacio: historia de reglas; cada reserva conserva la regla
-- vigente al crearse (vigente_desde). Se elimina con su espacio.
-- ---------------------------------------------------------------------
CREATE TABLE regla_espacio (
  id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  espacio_id                uuid NOT NULL REFERENCES espacio(id) ON DELETE CASCADE,
  hora_inicio               time NOT NULL,
  hora_fin                  time NOT NULL,
  duracion_bloque_min       integer NOT NULL CHECK (duracion_bloque_min BETWEEN 30 AND 480),
  anticipacion_min_horas    integer NOT NULL CHECK (anticipacion_min_horas BETWEEN 0 AND 168),
  anticipacion_max_dias     integer NOT NULL CHECK (anticipacion_max_dias BETWEEN 1 AND 90),
  max_reservas_semana       integer NOT NULL CHECK (max_reservas_semana BETWEEN 1 AND 14),
  plazo_cancelacion_horas   integer NOT NULL CHECK (plazo_cancelacion_horas BETWEEN 0 AND 72),
  vigente_desde             timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT regla_termino_posterior CHECK (hora_fin > hora_inicio),
  CONSTRAINT regla_espacio_vigencia_unica UNIQUE (espacio_id, vigente_desde)
);

-- ---------------------------------------------------------------------
-- bloqueo: mantención o evento de la comunidad
-- ---------------------------------------------------------------------
CREATE TABLE bloqueo (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  espacio_id  uuid NOT NULL REFERENCES espacio(id) ON DELETE RESTRICT,
  creado_por  uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  periodo     tstzrange NOT NULL CHECK (NOT isempty(periodo)),
  motivo      varchar(200) NOT NULL CHECK (length(trim(motivo)) > 0)
);

-- ---------------------------------------------------------------------
-- reserva: tabla central (texto de la sección 3.6.2)
-- ---------------------------------------------------------------------
CREATE TABLE reserva (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  codigo          text NOT NULL UNIQUE CHECK (codigo ~ '^R-[0-9]{4}-[0-9]{4}$'),
  espacio_id      uuid NOT NULL REFERENCES espacio(id) ON DELETE RESTRICT,
  departamento_id uuid NOT NULL REFERENCES departamento(id) ON DELETE RESTRICT,
  usuario_id      uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  periodo         tstzrange NOT NULL CHECK (NOT isempty(periodo)),
  estado          text NOT NULL DEFAULT 'confirmada'
                  CHECK (estado IN ('confirmada','cancelada','usada','inasistencia')),
  creada_por      text NOT NULL CHECK (creada_por IN ('residente','conserje')),
  creada_en       timestamptz NOT NULL DEFAULT now(),
  cancelada_en    timestamptz,
  CONSTRAINT reserva_fecha_cancelacion CHECK ((estado = 'cancelada') = (cancelada_en IS NOT NULL)),
  CONSTRAINT reserva_sin_solape
    EXCLUDE USING gist (espacio_id WITH =, periodo WITH &&) WHERE (estado = 'confirmada')
);
-- Límite semanal por departamento
CREATE INDEX reserva_depto_periodo ON reserva USING gist (departamento_id, periodo);

-- ---------------------------------------------------------------------
-- registro_uso: entrega, devolución y daños (conserjería)
-- En la versión 2.1, foto_url pasa a ser foto_clave (schema_cambios_v2_1.sql)
-- ---------------------------------------------------------------------
CREATE TABLE registro_uso (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reserva_id     uuid NOT NULL UNIQUE REFERENCES reserva(id) ON DELETE RESTRICT,
  conserje_id    uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  entrega_en     timestamptz,
  devolucion_en  timestamptz,
  dano           boolean NOT NULL DEFAULT false,
  dano_detalle   varchar(500),
  foto_url       text,
  CONSTRAINT registro_dano_descrito CHECK (NOT dano OR dano_detalle IS NOT NULL),
  CONSTRAINT registro_orden_fechas CHECK (
    devolucion_en IS NULL OR entrega_en IS NULL OR devolucion_en >= entrega_en),
  CONSTRAINT registro_foto_https CHECK (foto_url IS NULL OR foto_url LIKE 'https://%')
);

-- ---------------------------------------------------------------------
-- auditoria: acciones administrativas con valor anterior y nuevo (JSONB)
-- ---------------------------------------------------------------------
CREATE TABLE auditoria (
  id          bigserial PRIMARY KEY,
  usuario_id  uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  accion      text NOT NULL
              CHECK (accion IN ('crear','modificar','eliminar','validar','bloquear','ingresar')),
  entidad     text NOT NULL,
  entidad_id  uuid,
  detalle     jsonb,
  fecha_hora  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auditoria_entidad ON auditoria (entidad, entidad_id);
CREATE INDEX auditoria_fecha ON auditoria (fecha_hora);

-- =====================================================================
-- Mínimo privilegio (sección 3.7.2): la API usa el rol espaciocomun_app,
-- que lee, inserta y actualiza las tablas del negocio, no puede cambiar
-- el esquema y sobre la auditoría solo inserta y lee.
-- =====================================================================
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'espaciocomun_app') THEN
    CREATE ROLE espaciocomun_app NOLOGIN;
  END IF;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM espaciocomun_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO espaciocomun_app;
GRANT SELECT, INSERT, UPDATE
  ON departamento, usuario, espacio, regla_espacio, bloqueo, reserva, registro_uso
  TO espaciocomun_app;
GRANT SELECT, INSERT ON auditoria TO espaciocomun_app;
GRANT USAGE ON SEQUENCE auditoria_id_seq TO espaciocomun_app;
