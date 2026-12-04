import { execFileSync } from 'node:child_process';
import { createHmac } from 'node:crypto';
import path from 'node:path';
import { expect, Page } from '@playwright/test';

/** Cuentas de prueba de backend/app/datos_ejemplo.py (solo ambiente local y de prueba). */
export const CUENTAS = {
  residente: { correo: 'residente@espaciocomun.test', clave: 'Residente-Prueba-2026' },
  residente2: { correo: 'residente2@espaciocomun.test', clave: 'Residente2-Prueba-2026' },
  conserje: { correo: 'conserje@espaciocomun.test', clave: 'Conserje-Prueba-2026' },
  admin: { correo: 'admin@espaciocomun.test', clave: 'Admin-Prueba-2026!' },
  comite: { correo: 'comite@espaciocomun.test', clave: 'Comite-Prueba-2026' },
} as const;
export type Perfil = keyof typeof CUENTAS;
export const SECRETO_TOTP = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';
export const estado = (perfil: Perfil) => path.join(__dirname, '.sesiones', `${perfil}.json`);

/** Código TOTP de 6 dígitos (RFC 6238) para el administrador de prueba. */
export function totp(secreto = SECRETO_TOTP, momento = Date.now()): string {
  const alfabeto = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const c of secreto.replace(/=+$/, '')) bits += alfabeto.indexOf(c).toString(2).padStart(5, '0');
  const clave = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const contador = Buffer.alloc(8);
  contador.writeBigUInt64BE(BigInt(Math.floor(momento / 1000 / 30)));
  const h = createHmac('sha1', clave).update(contador).digest();
  const o = h[h.length - 1] & 0xf;
  const n = ((h[o] & 0x7f) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3];
  return String(n % 1_000_000).padStart(6, '0');
}

export async function ingresar(page: Page, perfil: Perfil, clave: string = CUENTAS[perfil].clave): Promise<void> {
  await page.goto('/ingresar');
  await page.getByLabel('Correo').fill(CUENTAS[perfil].correo);
  await page.getByLabel('Contraseña').fill(clave);
  await page.getByRole('button', { name: 'Ingresar' }).click();
  if (perfil === 'admin') {
    await page.getByLabel('Código de doble factor').fill(totp());
    await page.getByRole('button', { name: 'Verificar' }).click();
  }
  await expect(page.getByRole('button', { name: 'Salir' })).toBeVisible();
}

/** Prepara datos de prueba con el dueño del esquema (criterio de entrada del plan de pruebas). */
export function sql(consulta: string): string {
  const raiz = path.resolve(__dirname, '..', '..');
  return execFileSync('docker', ['compose', 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'espaciocomun',
    '-tAc', consulta], { cwd: raiz, encoding: 'utf-8' }).trim();
}

export async function idEspacio(page: Page, nombre: string): Promise<string> {
  await page.goto('/espacios');
  const tarjeta = page.locator('article', { has: page.getByRole('heading', { name: nombre }) });
  await tarjeta.getByRole('link', { name: 'Ver disponibilidad' }).click();
  await page.waitForURL(/\/espacios\/[0-9a-f-]{36}/);
  return page.url().split('/espacios/')[1].split('?')[0];
}

/** Abre el calendario en vista de día y avanza hasta encontrar un día con un bloque libre. */
export async function irABloqueLibre(page: Page, espacioId: string, desdeDias = 2): Promise<void> {
  await page.goto(`/espacios/${espacioId}`);
  for (let i = 0; i < desdeDias - 1; i++) await page.getByRole('button', { name: 'Siguiente' }).click();
  for (let intento = 0; intento < 12; intento++) {
    await page.getByRole('button', { name: 'Siguiente' }).click();
    await page.waitForTimeout(400);
    if (await page.locator('button.bloque.libre').count()) return;
  }
  throw new Error('No se encontró un bloque libre');
}
