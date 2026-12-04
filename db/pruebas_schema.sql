-- =====================================================================
-- EspacioComún · Pruebas de integración del modelo en PostgreSQL 16
-- Escenarios 1 a 26 de las tablas 29 y 30 del informe de la Unidad 2.
-- El escenario 27 (concurrencia) está en prueba_concurrencia.ps1 y los
-- escenarios 28 a 31 (versión 2.1) en pruebas_schema_v2_1.sql.
-- Se ejecuta como dueño del esquema sobre la base ya migrada:
--   psql -v ON_ERROR_STOP=1 -f db/pruebas_schema.sql
-- Todo ocurre dentro de una transacción que se deshace al final.
-- =====================================================================
\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE resultado (n int, escenario text, esperado text, obtenido text, cumple boolean);
GRANT INSERT ON resultado TO PUBLIC;

-- Ejecuta una sentencia y registra si la base la aceptó o la rechazó.
CREATE FUNCTION pg_temp.probar(p_n int, p_escenario text, p_sql text, p_aceptar boolean,
                               p_restriccion text DEFAULT NULL, p_rol text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_con text; v_msg text;
BEGIN
  BEGIN
    IF p_rol IS NOT NULL THEN EXECUTE format('SET LOCAL ROLE %I', p_rol); END IF;
    EXECUTE p_sql;
    IF p_rol IS NOT NULL THEN RESET ROLE; END IF;
    INSERT INTO resultado VALUES (p_n, p_escenario,
      CASE WHEN p_aceptar THEN 'Aceptar' ELSE 'Rechazar' END, 'Aceptada', p_aceptar);
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS v_con = CONSTRAINT_NAME, v_msg = MESSAGE_TEXT;
    INSERT INTO resultado VALUES (p_n, p_escenario,
      CASE WHEN p_aceptar THEN 'Aceptar' ELSE 'Rechazar' END,
      'Rechazada: ' || coalesce(nullif(v_con, ''), v_msg),
      NOT p_aceptar AND (p_restriccion IS NULL OR v_con = p_restriccion OR v_msg ILIKE '%' || p_restriccion || '%'));
  END;
END $$;

-- Bloque en la hora de Chile (nunca sumando 24 horas)
CREATE FUNCTION pg_temp.bloque(d date, ini time, fin time) RETURNS tstzrange LANGUAGE sql AS $$
  SELECT tstzrange((d + ini) AT TIME ZONE 'America/Santiago', (d + fin) AT TIME ZONE 'America/Santiago', '[)');
$$;

DO $$
DECLARE
  h       text := '$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHQ$aGFzaGhhc2g';
  dep     uuid; dep2 uuid; res uuid; con uuid; adm uuid; esp uuid; esp2 uuid; esp3 uuid;
  r2      uuid; r4 uuid; n int; plan text := ''; fila record;
BEGIN
  -- Datos base
  INSERT INTO departamento (torre, numero) VALUES ('T', '9901') RETURNING id INTO dep;
  INSERT INTO departamento (torre, numero) VALUES ('T', '9902') RETURNING id INTO dep2;
  INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado, hash_contrasena, consentimiento_en)
    VALUES (dep, 'Residente Prueba', 'residente.prueba@ejemplo.test', 'residente', 'propietario', 'activo', h, now()) RETURNING id INTO res;
  INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
    VALUES ('Conserje Prueba', 'conserje.prueba@ejemplo.test', 'conserje', 'activo', h, now()) RETURNING id INTO con;
  INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
    VALUES ('Admin Prueba', 'admin.prueba@ejemplo.test', 'administrador', 'activo', h, now()) RETURNING id INTO adm;
  INSERT INTO espacio (nombre, tipo, capacidad) VALUES ('Quincho prueba', 'quincho', 15) RETURNING id INTO esp;
  INSERT INTO espacio (nombre, tipo, capacidad) VALUES ('Cancha prueba', 'cancha', 20) RETURNING id INTO esp2;

  -- 1) Carga del esquema completo
  SELECT count(*) INTO n FROM information_schema.tables
   WHERE table_schema = 'public' AND table_name IN
     ('departamento','usuario','espacio','regla_espacio','bloqueo','reserva','registro_uso','auditoria');
  INSERT INTO resultado VALUES (1, 'Carga del esquema completo', '8 tablas creadas', n || ' tablas', n = 8);

  -- 2) Reserva confirmada 13:00 a 16:00
  PERFORM pg_temp.probar(2, 'Reserva confirmada 13:00 a 16:00', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9001', %L, %L, %L, pg_temp.bloque('2027-01-10','13:00','16:00'), 'residente')$f$,
    esp, dep, res), true);
  SELECT id INTO r2 FROM reserva WHERE codigo = 'R-2027-9001';

  -- 3) Otra reserva confirmada 15:00 a 18:00 en el mismo espacio
  PERFORM pg_temp.probar(3, 'Otra reserva confirmada 15:00 a 18:00 en el mismo espacio', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9002', %L, %L, %L, pg_temp.bloque('2027-01-10','15:00','18:00'), 'residente')$f$,
    esp, dep2, res), false, 'reserva_sin_solape');

  -- 4) Reserva contigua 16:00 a 19:00
  PERFORM pg_temp.probar(4, 'Reserva contigua 16:00 a 19:00', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9003', %L, %L, %L, pg_temp.bloque('2027-01-10','16:00','19:00'), 'residente')$f$,
    esp, dep2, res), true);
  SELECT id INTO r4 FROM reserva WHERE codigo = 'R-2027-9003';

  -- 5) Reserva cancelada que se solapa
  PERFORM pg_temp.probar(5, 'Reserva cancelada que se solapa', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por, estado, cancelada_en)
       VALUES ('R-2027-9004', %L, %L, %L, pg_temp.bloque('2027-01-10','13:00','16:00'), 'residente', 'cancelada', now())$f$,
    esp, dep2, res), true);

  -- 6) Reserva de un usuario inexistente
  PERFORM pg_temp.probar(6, 'Reserva de un usuario inexistente', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9005', %L, %L, gen_random_uuid(), pg_temp.bloque('2027-01-11','10:00','13:00'), 'residente')$f$,
    esp, dep), false, 'reserva_usuario_id_fkey');

  -- 7) Regla con duración de 10 minutos
  PERFORM pg_temp.probar(7, 'Regla con duración de 10 minutos', format(
    $f$INSERT INTO regla_espacio (espacio_id, hora_inicio, hora_fin, duracion_bloque_min, anticipacion_min_horas,
         anticipacion_max_dias, max_reservas_semana, plazo_cancelacion_horas, vigente_desde)
       VALUES (%L, '10:00', '22:00', 10, 24, 14, 2, 24, '2026-12-01')$f$, esp), false, 'regla_espacio_duracion_bloque_min_check');

  -- 8) Regla válida de 180 minutos
  PERFORM pg_temp.probar(8, 'Regla válida de 180 minutos', format(
    $f$INSERT INTO regla_espacio (espacio_id, hora_inicio, hora_fin, duracion_bloque_min, anticipacion_min_horas,
         anticipacion_max_dias, max_reservas_semana, plazo_cancelacion_horas, vigente_desde)
       VALUES (%L, '10:00', '22:00', 180, 24, 14, 2, 24, '2026-12-01')$f$, esp), true);

  -- 9) Daño sin descripción
  PERFORM pg_temp.probar(9, 'Daño sin descripción', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, dano) VALUES (%L, %L, now(), true)$f$,
    r2, con), false, 'registro_dano_descrito');

  -- 10) Foto con clave fuera del patrón (una URL HTTP)
  PERFORM pg_temp.probar(10, 'Foto con clave fuera del patrón (URL HTTP)', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, dano, dano_detalle, foto_clave)
       VALUES (%L, %L, now(), true, 'Red del arco sur rota', 'http://fotos.ejemplo/dano.jpg')$f$,
    r2, con), false, 'registro_foto_clave_valida');

  -- 11) Daño descrito con clave de foto válida
  PERFORM pg_temp.probar(11, 'Daño descrito con clave de foto válida', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, devolucion_en, dano, dano_detalle, foto_clave)
       VALUES (%L, %L, now(), now() + interval '3 hours', true, 'Red del arco sur rota', %L)$f$,
    r2, con, 'danos/' || r2 || '/' || gen_random_uuid() || '.jpg'), true);

  -- 12) Registro de auditoría con JSON
  INSERT INTO auditoria (usuario_id, accion, entidad, entidad_id, detalle)
    VALUES (adm, 'modificar', 'regla_espacio', esp, '{"max_reservas_semana": [3, 2]}');
  SELECT count(*) INTO n FROM auditoria
   WHERE entidad = 'regla_espacio' AND entidad_id = esp AND (detalle->'max_reservas_semana'->>1) = '2';
  INSERT INTO resultado VALUES (12, 'Registro de auditoría con JSON', 'Aceptar y consultar',
    CASE WHEN n = 1 THEN 'detalle->''max_reservas_semana''->>1 devuelve 2' ELSE 'no encontrado' END, n = 1);

  -- 13) Carga de 1.460 reservas y consulta de disponibilidad de un día
  --     (cuatro bloques diarios durante un año en el espacio consultado y el mismo volumen
  --      en otro espacio, como ocurre en un condominio con varios espacios)
  INSERT INTO espacio (nombre, tipo, capacidad) VALUES ('Sala prueba', 'sala', 30) RETURNING id INTO esp3;
  INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
  SELECT format('R-%s-%s', 2028 + x, lpad((d * 4 + b + 1)::text, 4, '0')), CASE x WHEN 0 THEN esp2 ELSE esp3 END,
         CASE WHEN (d + b) % 2 = 0 THEN dep ELSE dep2 END, res,
         pg_temp.bloque(date '2028-01-01' + d, time '10:00' + b * interval '3 hours',
                        time '13:00' + b * interval '3 hours'), 'residente'
    FROM generate_series(0, 364) d, generate_series(0, 3) b, generate_series(0, 1) x;
  ANALYZE reserva;
  FOR fila IN EXECUTE
    'EXPLAIN SELECT lower(periodo), upper(periodo) FROM reserva
      WHERE espacio_id = $1 AND estado = ''confirmada''
        AND periodo && tstzrange((date ''2028-06-15'')::timestamp AT TIME ZONE ''America/Santiago'',
                                 (date ''2028-06-16'')::timestamp AT TIME ZONE ''America/Santiago'', ''[)'')'
    USING esp2
  LOOP plan := plan || fila."QUERY PLAN" || ' '; END LOOP;
  SELECT count(*) INTO n FROM reserva WHERE espacio_id = esp2;
  INSERT INTO resultado VALUES (13, 'Carga de 1.460 reservas y consulta de disponibilidad de un día', 'Usar un índice',
    n || ' reservas; ' || CASE WHEN plan LIKE '%reserva_sin_solape%' THEN 'usa el índice GiST reserva_sin_solape' ELSE plan END,
    n = 1460 AND plan LIKE '%reserva_sin_solape%');

  -- 14) Inyección SQL en el correo
  CREATE TEMP TABLE usuario_inyeccion (correo text);
  INSERT INTO usuario_inyeccion VALUES ('a@x.cl'), ('b@x.cl'), ('c@x.cl');
  DECLARE entrada text := $e$' OR '1'='1$e$; concatenada int; parametrizada int;
  BEGIN
    EXECUTE 'SELECT count(*) FROM usuario_inyeccion WHERE correo = ''' || entrada || '''' INTO concatenada;
    EXECUTE 'SELECT count(*) FROM usuario_inyeccion WHERE correo = $1' INTO parametrizada USING entrada;
    INSERT INTO resultado VALUES (14, 'Inyección SQL en el correo', 'Consulta parametrizada no devuelve filas',
      format('concatenada devuelve %s filas (vulnerable); parametrizada, %s', concatenada, parametrizada),
      concatenada = 3 AND parametrizada = 0);
  END;

  -- 15) Usuario con rol comité, sin departamento
  PERFORM pg_temp.probar(15, 'Usuario con rol comité, sin departamento', format(
    $f$INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
       VALUES ('Comité Prueba', 'comite.prueba@ejemplo.test', 'comite', 'activo', %L, now())$f$, h), true);

  -- 16) Residente sin departamento
  PERFORM pg_temp.probar(16, 'Residente sin departamento', format(
    $f$INSERT INTO usuario (nombre, correo, rol, tipo_residente, hash_contrasena, consentimiento_en)
       VALUES ('Sin Depto', 'sin.depto@ejemplo.test', 'residente', 'arrendatario', %L, now())$f$, h),
    false, 'usuario_residente_con_departamento');

  -- 17) Conserje asociado a un departamento
  PERFORM pg_temp.probar(17, 'Conserje asociado a un departamento', format(
    $f$INSERT INTO usuario (departamento_id, nombre, correo, rol, hash_contrasena, consentimiento_en)
       VALUES (%L, 'Conserje Depto', 'conserje.depto@ejemplo.test', 'conserje', %L, now())$f$, dep, h),
    false, 'usuario_residente_con_departamento');

  -- 18) Estado de cuenta no permitido («suspendido»)
  PERFORM pg_temp.probar(18, 'Estado de cuenta no permitido («suspendido»)', format(
    $f$INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
       VALUES ('Suspendido', 'suspendido@ejemplo.test', 'conserje', 'suspendido', %L, now())$f$, h),
    false, 'usuario_estado_check');

  -- 19) Reserva sin departamento
  PERFORM pg_temp.probar(19, 'Reserva sin departamento', format(
    $f$INSERT INTO reserva (codigo, espacio_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9006', %L, %L, pg_temp.bloque('2027-01-12','10:00','13:00'), 'residente')$f$, esp, res),
    false, 'departamento_id');

  -- 20) Reserva cancelada sin fecha de cancelación
  PERFORM pg_temp.probar(20, 'Reserva cancelada sin fecha de cancelación', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por, estado)
       VALUES ('R-2027-9007', %L, %L, %L, pg_temp.bloque('2027-01-12','10:00','13:00'), 'residente', 'cancelada')$f$,
    esp, dep, res), false, 'reserva_fecha_cancelacion');

  -- 21) Devolución anterior a la entrega
  PERFORM pg_temp.probar(21, 'Devolución anterior a la entrega', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, devolucion_en)
       VALUES (%L, %L, now(), now() - interval '1 hour')$f$, r4, con), false, 'registro_orden_fechas');

  -- 22) Correo repetido con mayúsculas
  PERFORM pg_temp.probar(22, 'Correo repetido con mayúsculas', format(
    $f$INSERT INTO usuario (nombre, correo, rol, hash_contrasena, consentimiento_en)
       VALUES ('Repetido', 'ADMIN.Prueba@Ejemplo.TEST', 'conserje', %L, now())$f$, h), false, 'usuario_correo_unico');

  -- 23) Contraseña guardada sin Argon2id
  PERFORM pg_temp.probar(23, 'Contraseña guardada sin Argon2id',
    $f$INSERT INTO usuario (nombre, correo, rol, hash_contrasena, consentimiento_en)
       VALUES ('Texto plano', 'texto.plano@ejemplo.test', 'conserje', 'MiClaveSecreta2026', now())$f$,
    false, 'usuario_hash_contrasena_check');

  -- 24) La API (rol espaciocomun_app) crea una reserva válida
  PERFORM pg_temp.probar(24, 'La API (rol espaciocomun_app) crea una reserva válida', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9008', %L, %L, %L, pg_temp.bloque('2027-01-13','10:00','13:00'), 'residente')$f$,
    esp, dep, res), true, NULL, 'espaciocomun_app');

  -- 25) La API intenta modificar la auditoría
  PERFORM pg_temp.probar(25, 'La API intenta modificar la auditoría',
    $f$UPDATE auditoria SET detalle = '{}'::jsonb$f$, false, 'permission denied', 'espaciocomun_app');

  -- 26) La API intenta borrar la tabla de reservas
  PERFORM pg_temp.probar(26, 'La API intenta borrar la tabla de reservas',
    'DROP TABLE reserva', false, 'must be owner', 'espaciocomun_app');
END $$;

SELECT n AS "N.°", escenario AS "Escenario", esperado AS "Esperado", obtenido AS "Resultado",
       CASE WHEN cumple THEN 'Cumple' ELSE 'NO CUMPLE' END AS "Estado"
  FROM resultado ORDER BY n;

DO $$
DECLARE total int; ok int;
BEGIN
  SELECT count(*), count(*) FILTER (WHERE cumple) INTO total, ok FROM resultado;
  RAISE NOTICE 'Resultado: % de % escenarios cumplen lo esperado', ok, total;
  IF ok <> total THEN RAISE EXCEPTION 'Hay escenarios que no cumplen'; END IF;
END $$;

ROLLBACK;
