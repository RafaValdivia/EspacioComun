-- =====================================================================
-- EspacioComún · Cambios versión 2.2: soporte que la API necesita para
-- cumplir las políticas del informe de la Unidad 2 (tabla 33) y las
-- historias HU07 y HU09. No cambia las 8 tablas del modelo; agrega:
--   * sesion            Sesión en el servidor: expira tras 30 min sin
--                       actividad y se invalida al cerrar sesión o al
--                       cambiar la contraseña; guarda el token anti-CSRF
--                       (con hash) y la hora del último ingreso
--                       (reautenticación de 15 minutos).
--   * token_un_uso      Enlaces de un solo uso guardados con hash:
--                       recuperación de contraseña (30 min) y cancelación
--                       desde el correo (vigente hasta el inicio del bloque).
--   * lista_espera      HU09 (tabla nombrada en la historia).
--   * reserva_contador  Correlativo anual del código R-AAAA-NNNN.
--   * usuario: secreto TOTP cifrado (ECS-08), doble factor activo y la
--     fecha en que el residente pidió eliminar sus datos (HU04, criterio 5).
--   * reserva: fecha de envío del recordatorio (HU07, sin duplicados).
-- =====================================================================

ALTER TABLE usuario
  ADD COLUMN totp_secreto_cifrado      text,
  ADD COLUMN totp_activo               boolean NOT NULL DEFAULT false,
  ADD COLUMN eliminacion_solicitada_en timestamptz,
  ADD CONSTRAINT usuario_totp_con_secreto CHECK (NOT totp_activo OR totp_secreto_cifrado IS NOT NULL);

ALTER TABLE reserva ADD COLUMN recordatorio_enviado_en timestamptz;

CREATE TABLE sesion (
  id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash                text NOT NULL UNIQUE,
  csrf_hash                 text NOT NULL,
  usuario_id                uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  segundo_factor_pendiente  boolean NOT NULL DEFAULT false,
  creada_en                 timestamptz NOT NULL DEFAULT now(),
  autenticado_en            timestamptz NOT NULL DEFAULT now(),
  ultima_actividad          timestamptz NOT NULL DEFAULT now(),
  expira_en                 timestamptz NOT NULL,
  cerrada_en                timestamptz
);
CREATE INDEX sesion_usuario ON sesion (usuario_id) WHERE cerrada_en IS NULL;

CREATE TABLE token_un_uso (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash  text NOT NULL UNIQUE,
  tipo        text NOT NULL CHECK (tipo IN ('recuperacion','cancelacion')),
  usuario_id  uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  reserva_id  uuid REFERENCES reserva(id) ON DELETE RESTRICT,
  creado_en   timestamptz NOT NULL DEFAULT now(),
  expira_en   timestamptz NOT NULL,
  usado_en    timestamptz,
  CONSTRAINT token_cancelacion_con_reserva CHECK ((tipo = 'cancelacion') = (reserva_id IS NOT NULL))
);

CREATE TABLE lista_espera (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  espacio_id       uuid NOT NULL REFERENCES espacio(id) ON DELETE RESTRICT,
  periodo          tstzrange NOT NULL CHECK (NOT isempty(periodo)),
  departamento_id  uuid NOT NULL REFERENCES departamento(id) ON DELETE RESTRICT,
  usuario_id       uuid NOT NULL REFERENCES usuario(id) ON DELETE RESTRICT,
  estado           text NOT NULL DEFAULT 'en_espera'
                   CHECK (estado IN ('en_espera','notificada','asignada','vencida')),
  creada_en        timestamptz NOT NULL DEFAULT now(),
  notificada_en    timestamptz,
  plazo_hasta      timestamptz,
  CONSTRAINT lista_espera_notificada_con_plazo CHECK (estado <> 'notificada' OR plazo_hasta IS NOT NULL),
  CONSTRAINT lista_espera_unica UNIQUE (espacio_id, periodo, departamento_id)
);
CREATE INDEX lista_espera_bloque ON lista_espera USING gist (espacio_id, periodo);

CREATE TABLE reserva_contador (
  anio    integer PRIMARY KEY,
  ultimo  integer NOT NULL CHECK (ultimo BETWEEN 1 AND 9999)
);

-- Código R-AAAA-NNNN correlativo por año (hora de Chile). La fila del año
-- queda bloqueada hasta el fin de la transacción, así no hay saltos ni
-- códigos repetidos aunque una reserva falle.
CREATE FUNCTION siguiente_codigo_reserva() RETURNS text LANGUAGE sql AS $$
  INSERT INTO reserva_contador AS c (anio, ultimo)
  VALUES (extract(year FROM now() AT TIME ZONE 'America/Santiago')::int, 1)
  ON CONFLICT (anio) DO UPDATE SET ultimo = c.ultimo + 1
  RETURNING 'R-' || anio::text || '-' || lpad(ultimo::text, 4, '0');
$$;

-- Mínimo privilegio para las tablas nuevas
GRANT SELECT, INSERT, UPDATE ON sesion, token_un_uso, lista_espera, reserva_contador TO espaciocomun_app;
-- DELETE /bloqueos/{id} (tabla 32): única eliminación que hace la API
GRANT DELETE ON bloqueo TO espaciocomun_app;
GRANT EXECUTE ON FUNCTION siguiente_codigo_reserva() TO espaciocomun_app;
