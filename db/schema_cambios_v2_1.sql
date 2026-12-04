-- =====================================================================
-- EspacioComún · Parche versión 2.1 (Informe Unidad 2, sección 3.6.2)
--   1) Clave de la foto en bucket privado: danos/{reserva_id}/{uuid}.jpg|.png
--   2) Un bloqueo impide nuevas reservas confirmadas del mismo espacio
--   3) crear_bloqueo(): inserta el bloqueo y cancela las reservas afectadas
--   4) Índice (espacio_id, periodo) en bloqueo
-- La zona horaria America/Santiago se aplica al armar bloques y días con
-- AT TIME ZONE (nunca sumando 24 horas).
-- =====================================================================

-- 1) Clave de la foto (bucket privado)
ALTER TABLE registro_uso DROP CONSTRAINT registro_foto_https;
ALTER TABLE registro_uso RENAME COLUMN foto_url TO foto_clave;
ALTER TABLE registro_uso ADD CONSTRAINT registro_foto_clave_valida CHECK (
  foto_clave IS NULL OR (
    foto_clave ~ '^danos/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|png)$'
    AND split_part(foto_clave, '/', 2) = reserva_id::text));

-- 2) Un bloqueo impide nuevas reservas confirmadas del mismo espacio
CREATE FUNCTION reserva_valida_bloqueo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM espacio WHERE id = NEW.espacio_id FOR SHARE;  -- serializa con crear_bloqueo()
  IF EXISTS (SELECT 1 FROM bloqueo b
             WHERE b.espacio_id = NEW.espacio_id AND b.periodo && NEW.periodo) THEN
    RAISE EXCEPTION 'El espacio está bloqueado en ese horario'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'reserva_sin_bloqueo';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER reserva_sin_bloqueo BEFORE INSERT OR UPDATE OF espacio_id, periodo, estado
  ON reserva FOR EACH ROW WHEN (NEW.estado = 'confirmada')
  EXECUTE FUNCTION reserva_valida_bloqueo();

-- 3) crear_bloqueo(espacio, periodo, motivo, usuario): inserta el bloqueo y
--    cancela, en la misma transacción, las reservas confirmadas que se
--    solapan. Devuelve sus códigos para que el servicio de correo avise.
CREATE FUNCTION crear_bloqueo(p_espacio uuid, p_periodo tstzrange, p_motivo text, p_usuario uuid)
RETURNS TABLE (bloqueo_id uuid, reserva_id uuid, codigo text, usuario_id uuid, departamento_id uuid)
LANGUAGE plpgsql AS $$
DECLARE
  v_bloqueo uuid;
BEGIN
  PERFORM 1 FROM espacio WHERE id = p_espacio FOR UPDATE;  -- serializa con las reservas
  INSERT INTO bloqueo (espacio_id, creado_por, periodo, motivo)
  VALUES (p_espacio, p_usuario, p_periodo, p_motivo)
  RETURNING id INTO v_bloqueo;

  RETURN QUERY
  UPDATE reserva r
     SET estado = 'cancelada', cancelada_en = now()
   WHERE r.espacio_id = p_espacio
     AND r.estado = 'confirmada'
     AND r.periodo && p_periodo
  RETURNING v_bloqueo, r.id, r.codigo, r.usuario_id, r.departamento_id;

  IF NOT FOUND THEN
    RETURN QUERY SELECT v_bloqueo, NULL::uuid, NULL::text, NULL::uuid, NULL::uuid;
  END IF;
END $$;

-- 4) Índice para buscar bloqueos de un espacio en un periodo
CREATE INDEX bloqueo_espacio_periodo ON bloqueo USING gist (espacio_id, periodo);

GRANT EXECUTE ON FUNCTION crear_bloqueo(uuid, tstzrange, text, uuid) TO espaciocomun_app;
