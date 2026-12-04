import { chromium, FullConfig } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { estado, ingresar, Perfil, sql } from './ayudas';

/** Inicia sesión una vez por perfil (el inicio de sesión admite 10 intentos por minuto por IP)
 *  y deja una reserva en curso hoy para probar la agenda de conserjería. */
export default async function preparacion(config: FullConfig): Promise<void> {
  mkdirSync(path.join(__dirname, '.sesiones'), { recursive: true });
  const navegador = await chromium.launch();
  for (const perfil of ['residente', 'residente2', 'conserje', 'admin', 'comite'] as Perfil[]) {
    const contexto = await navegador.newContext({ baseURL: config.projects[0].use.baseURL });
    const page = await contexto.newPage();
    await ingresar(page, perfil);
    await contexto.storageState({ path: estado(perfil) });
    await contexto.close();
  }
  await navegador.close();
  // Reserva de la piscina que comenzó hace 10 minutos (para registrar entrega, devolución y daño)
  // Las pruebas reservan en el Quincho jardín y la Sala multiuso: se liberan sus bloques futuros
  sql(`UPDATE reserva SET estado = 'cancelada', cancelada_en = now()
        WHERE estado = 'confirmada' AND lower(periodo) > now() + interval '1 day'
          AND espacio_id IN (SELECT id FROM espacio WHERE nombre IN ('Quincho jardín', 'Sala multiuso'))`);
  sql(`DELETE FROM registro_uso WHERE reserva_id IN (SELECT id FROM reserva WHERE codigo LIKE 'R-1999-%');
       DELETE FROM token_un_uso WHERE reserva_id IN (SELECT id FROM reserva WHERE codigo LIKE 'R-1999-%');
       DELETE FROM reserva WHERE codigo LIKE 'R-1999-%';
       INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por)
       SELECT 'R-1999-0001', e.id, d.id, u.id, tstzrange(now() - interval '10 minutes', now() + interval '50 minutes', '[)'), 'residente'
         FROM espacio e, departamento d, usuario u
        WHERE e.nombre = 'Piscina (temporada)' AND d.torre = 'A' AND d.numero = '405' AND u.correo = 'residente2@espaciocomun.test';
       INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por, creada_en)
       SELECT 'R-1999-0002', e.id, d.id, u.id, tstzrange(now() + interval '12 hours', now() + interval '14 hours', '[)'),
              'residente', now() - interval '2 days'
         FROM espacio e, departamento d, usuario u
        WHERE e.nombre = 'Piscina (temporada)' AND d.torre = 'B' AND d.numero = '1203' AND u.correo = 'residente@espaciocomun.test'`);
}
