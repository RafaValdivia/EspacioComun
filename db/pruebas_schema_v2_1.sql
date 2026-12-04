-- =====================================================================
-- EspacioComún · Escenarios 28 a 31 (cambios de la versión 2.1)
-- Tabla 30 del informe de la Unidad 2: bloqueos, clave de la foto y
-- zona horaria. Se ejecuta sobre la base migrada y se deshace al final.
-- =====================================================================
\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE resultado (n int, escenario text, esperado text, obtenido text, cumple boolean);

CREATE FUNCTION pg_temp.probar(p_n int, p_escenario text, p_sql text, p_aceptar boolean, p_restriccion text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_con text; v_msg text;
BEGIN
  BEGIN
    EXECUTE p_sql;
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

CREATE FUNCTION pg_temp.bloque(d date, ini time, fin time) RETURNS tstzrange LANGUAGE sql AS $$
  SELECT tstzrange((d + ini) AT TIME ZONE 'America/Santiago', (d + fin) AT TIME ZONE 'America/Santiago', '[)');
$$;

DO $$
DECLARE
  h    text := '$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHQ$aGFzaGhhc2g';
  dep  uuid; res uuid; con uuid; adm uuid; esp uuid; r1 uuid; otra uuid;
  cancelada_codigo text; n int; horas_cambio numeric; horas_normal numeric;
BEGIN
  INSERT INTO departamento (torre, numero) VALUES ('T', '9911') RETURNING id INTO dep;
  INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado, hash_contrasena, consentimiento_en)
    VALUES (dep, 'Residente v21', 'residente.v21@ejemplo.test', 'residente', 'arrendatario', 'activo', h, now()) RETURNING id INTO res;
  INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
    VALUES ('Conserje v21', 'conserje.v21@ejemplo.test', 'conserje', 'activo', h, now()) RETURNING id INTO con;
  INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
    VALUES ('Admin v21', 'admin.v21@ejemplo.test', 'administrador', 'activo', h, now()) RETURNING id INTO adm;
  INSERT INTO espacio (nombre, tipo, capacidad) VALUES ('Sala v21', 'sala', 30) RETURNING id INTO esp;

  -- 28) Reserva confirmada sobre un bloqueo del mismo espacio
  INSERT INTO bloqueo (espacio_id, creado_por, periodo, motivo)
    VALUES (esp, adm, pg_temp.bloque('2027-01-11', '00:00', '23:59'), 'Mantención');
  PERFORM pg_temp.probar(28, 'Reserva confirmada sobre un bloqueo del mismo espacio', format(
    $f$INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       VALUES ('R-2027-9101', %L, %L, %L, pg_temp.bloque('2027-01-11','13:00','16:00'), 'residente')$f$,
    esp, dep, res), false, 'reserva_sin_bloqueo');

  -- 29) Crear un bloqueo que cruza una reserva confirmada
  INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
    VALUES ('R-2027-9102', esp, dep, res, pg_temp.bloque('2027-01-12', '13:00', '16:00'), 'residente')
    RETURNING id INTO r1;
  SELECT count(*) FILTER (WHERE codigo IS NOT NULL), max(codigo) INTO n, cancelada_codigo
    FROM crear_bloqueo(esp, pg_temp.bloque('2027-01-12', '09:00', '15:00'), 'Evento de la comunidad', adm);
  BEGIN
    INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
      VALUES ('R-2027-9103', esp, dep, res, pg_temp.bloque('2027-01-12', '15:00', '18:00'), 'residente')
      RETURNING id INTO otra;
  EXCEPTION WHEN OTHERS THEN otra := NULL;
  END;
  INSERT INTO resultado VALUES (29, 'Crear un bloqueo que cruza una reserva confirmada', 'Cancelar la reserva afectada',
    format('crear_bloqueo() cancela %s reserva y devuelve %s; contigua posterior %s', n, cancelada_codigo,
           CASE WHEN otra IS NULL THEN 'rechazada' ELSE 'aceptada' END),
    n = 1 AND cancelada_codigo = 'R-2027-9102'
      AND (SELECT estado FROM reserva WHERE id = r1) = 'cancelada' AND otra IS NOT NULL);

  -- 30) Clave de foto de otra reserva o con extensión no permitida (.gif)
  PERFORM pg_temp.probar(30, 'Clave de foto de otra reserva', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, dano, dano_detalle, foto_clave)
       VALUES (%L, %L, now(), true, 'Silla rota', %L)$f$,
    otra, con, 'danos/' || r1 || '/' || gen_random_uuid() || '.jpg'), false, 'registro_foto_clave_valida');
  PERFORM pg_temp.probar(30, 'Clave de foto con extensión no permitida (.gif)', format(
    $f$INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, dano, dano_detalle, foto_clave)
       VALUES (%L, %L, now(), true, 'Silla rota', %L)$f$,
    otra, con, 'danos/' || otra || '/' || gen_random_uuid() || '.gif'), false, 'registro_foto_clave_valida');

  -- 31) Día con cambio de horario (3 de abril de 2027), armado con AT TIME ZONE
  SELECT extract(epoch FROM upper(p) - lower(p)) / 3600 INTO horas_cambio
    FROM (SELECT tstzrange((date '2027-04-03')::timestamp AT TIME ZONE 'America/Santiago',
                           (date '2027-04-04')::timestamp AT TIME ZONE 'America/Santiago', '[)') AS p) x;
  SELECT extract(epoch FROM upper(p) - lower(p)) / 3600 INTO horas_normal
    FROM (SELECT tstzrange((date '2027-04-10')::timestamp AT TIME ZONE 'America/Santiago',
                           (date '2027-04-11')::timestamp AT TIME ZONE 'America/Santiago', '[)') AS p) x;
  INSERT INTO resultado VALUES (31, 'Día con cambio de horario (3 de abril de 2027)', 'Rango de 25 horas',
    format('el día local dura %s horas; un día normal, %s', horas_cambio, horas_normal),
    horas_cambio = 25 AND horas_normal = 24);
END $$;

SELECT n AS "N.°", escenario AS "Escenario", esperado AS "Esperado", obtenido AS "Resultado",
       CASE WHEN cumple THEN 'Cumple' ELSE 'NO CUMPLE' END AS "Estado"
  FROM resultado ORDER BY n;

DO $$
DECLARE total int; ok int;
BEGIN
  SELECT count(*), count(*) FILTER (WHERE cumple) INTO total, ok FROM resultado;
  RAISE NOTICE 'Resultado: % de % casos cumplen lo esperado', ok, total;
  IF ok <> total THEN RAISE EXCEPTION 'Hay escenarios que no cumplen'; END IF;
END $$;

ROLLBACK;
