/**
 * Pruebas automatizadas de interfaz (Informe Unidad 2, sección 3.8.4 y tabla 39), ahora sobre la
 * aplicación real: 4 flujos en un celular de 390 píxeles, los casos PI-01 a PI-08, PF-02, PS-02,
 * PS-04, PS-05 y PS-06, y la verificación de adaptabilidad (12 pantallas en 4 anchos, tabla 23).
 */
import { Browser, expect, Page, test } from '@playwright/test';
import { estado, idEspacio, irABloqueLibre, Perfil, sql, totp } from './ayudas';

test.describe.configure({ mode: 'serial' });

let quinchoJardin = '';
let diaReservado = '';
let horarioReservado = '';

async function contexto(browser: Browser, perfil?: Perfil): Promise<Page> {
  const ctx = await browser.newContext(perfil ? { storageState: estado(perfil) } : {});
  return ctx.newPage();
}

async function confirmarPrimerLibre(page: Page): Promise<string> {
  const bloque = page.locator('button.bloque.libre').first();
  const horario = (await bloque.locator('strong').textContent()) ?? '';
  await bloque.click();
  await page.getByRole('button', { name: 'Confirmar reserva' }).click();
  return horario;
}

test('PI-01 · Reservar un bloque libre: confirmada con código y el bloque queda «Tu reserva»', async ({ browser }) => {
  const page = await contexto(browser, 'residente');
  quinchoJardin = await idEspacio(page, 'Quincho jardín');
  await irABloqueLibre(page, quinchoJardin);
  diaReservado = await page.locator('#fecha').inputValue();
  horarioReservado = await confirmarPrimerLibre(page);
  await expect(page.getByText('Reserva confirmada')).toBeVisible();
  await expect(page.getByText(/Código: R-\d{4}-\d{4}/)).toBeVisible();
  await page.getByRole('link', { name: 'Volver al calendario' }).click();
  await expect(page.locator('button.bloque.propia', { hasText: horarioReservado })).toContainText('Tu reserva');
});

test('PI-02 · Otro departamento ve el bloque «Reservado», sin nombre', async ({ browser }) => {
  const page = await contexto(browser, 'residente2');
  await page.goto(`/espacios/${quinchoJardin}?dia=${diaReservado}`);
  const bloque = page.locator('button.bloque', { hasText: horarioReservado });
  await expect(bloque).toHaveClass(/reservado/);
  await expect(bloque).toContainText('Reservado');
  await expect(bloque).not.toContainText('Libre');
  await expect(bloque).not.toContainText(/B-1203|González/);
});

test('PI-03 · Límite semanal: la tercera reserva de la semana se rechaza explicando la regla', async ({ browser }) => {
  const page = await contexto(browser, 'residente');
  await page.goto(`/espacios/${quinchoJardin}?dia=${diaReservado}`);
  await confirmarPrimerLibre(page);
  await expect(page.getByText('Reserva confirmada')).toBeVisible();
  await page.goto(`/espacios/${quinchoJardin}?dia=${diaReservado}`);
  await expect(page.getByText(/Te quedan 0 de 2 reservas/)).toBeVisible();
  await confirmarPrimerLibre(page);
  await expect(page.getByRole('alert')).toContainText(/ya tiene 2 reservas.*el máximo es 2/);
});

test('PI-04 · Anticipación mínima: los bloques de hoy quedan deshabilitados', async ({ browser }) => {
  const page = await contexto(browser, 'residente');
  const cancha = await idEspacio(page, 'Cancha multiuso');
  const hoy = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Santiago' }).format(new Date());
  await page.goto(`/espacios/${cancha}?dia=${hoy}`);
  await expect(page.locator('button.bloque')).toHaveCount(13);
  await expect(page.locator('button.bloque.libre')).toHaveCount(0);
  for (const b of await page.locator('button.bloque').all()) {
    await expect(b).toHaveAttribute('aria-disabled', 'true');
  }
});

test('PI-05 · Choque simultáneo: si otro confirmó antes, no se crea y se sugieren bloques', async ({ browser }) => {
  const a = await contexto(browser, 'residente');
  const b = await contexto(browser, 'residente2');
  const sala = await idEspacio(a, 'Sala multiuso');
  await irABloqueLibre(a, sala, 5);
  await a.locator('button.bloque.libre').first().click();
  await a.waitForURL(/\/reservar\?/);
  await b.goto(a.url());  // la otra persona abre la misma confirmación
  await expect(b.getByRole('button', { name: 'Confirmar reserva' })).toBeVisible();
  await a.getByRole('button', { name: 'Confirmar reserva' }).click();
  await expect(a.getByText('Reserva confirmada')).toBeVisible();
  await b.getByRole('button', { name: 'Confirmar reserva' }).click();
  await expect(b.getByRole('alert')).toContainText('ya fue tomado');
  await expect(b.getByText('Bloques libres que te sugerimos:')).toBeVisible();
});

test('PI-06 · Cancelación: dentro del plazo se cancela; fuera del plazo no aparece el botón', async ({ browser }) => {
  const page = await contexto(browser, 'residente');
  await page.goto('/mis-reservas');
  const fuera = page.locator('article', { hasText: 'R-1999-0002' });
  await expect(fuera).toContainText('Fuera de plazo');
  await expect(fuera.getByRole('button', { name: 'Cancelar reserva' })).toHaveCount(0);
  const tarjeta = page.locator('article', { has: page.getByRole('button', { name: 'Cancelar reserva' }) }).first();
  await tarjeta.getByRole('button', { name: 'Cancelar reserva' }).click();
  await page.getByRole('button', { name: 'Sí, cancelar' }).click();
  await expect(page.getByRole('status')).toContainText('cancelada');
});

test('PI-07 y PS-02 · Daño: se exige descripción y el texto con <img onerror> se muestra como texto', async ({ browser }) => {
  const page = await contexto(browser, 'conserje');
  await page.goto('/agenda');
  const fila = page.locator('tr', { hasText: 'R-1999-0001' });
  await fila.getByRole('button', { name: 'Entrega' }).click();
  await expect(fila).toContainText('Entregado');
  await fila.getByRole('button', { name: 'Registrar daño' }).click();
  await page.getByLabel('Descripción del daño (obligatoria)').fill('corta');
  await page.getByRole('button', { name: 'Guardar devolución con daño' }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('al menos 10 caracteres');
  const ataque = '<img src=x onerror="window.__xss=1"> Borde de la piscina trizado';
  await page.getByLabel('Descripción del daño (obligatoria)').fill(ataque);
  await page.getByRole('button', { name: 'Guardar devolución con daño' }).click();
  await expect(page.getByText('Se avisó al administrador')).toBeVisible();
  await page.locator('tr', { hasText: 'R-1999-0001' }).getByRole('button', { name: 'Ver registro' }).click();
  await expect(page.getByRole('dialog')).toContainText(ataque);
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  await expect(page.getByRole('dialog').locator('img')).toHaveCount(0);
});

test('PI-08 · Reglas: término antes del inicio se rechaza; un cambio válido queda en la auditoría', async ({ browser }) => {
  const page = await contexto(browser, 'admin');
  await page.goto('/admin/reglas');
  await page.getByLabel('Espacio').selectOption({ label: 'Quincho jardín' });
  await page.getByLabel('Hora de término').selectOption('09:00');
  await page.getByRole('button', { name: 'Guardar reglas' }).click();
  await expect(page.getByRole('alert')).toContainText('posterior');
  await page.getByLabel('Hora de término').selectOption('22:00');
  await page.getByLabel('Reservas por departamento a la semana').fill('3');
  await page.getByRole('button', { name: 'Guardar reglas' }).click();
  await expect(page.getByRole('status')).toContainText('Reglas guardadas');
  await expect(page.getByText('{"max_reservas_semana":[2,3]}').first()).toBeVisible();
  await page.getByLabel('Reservas por departamento a la semana').fill('2');  // se restituye el valor del reglamento
  await page.getByRole('button', { name: 'Guardar reglas' }).click();
  await expect(page.getByText('{"max_reservas_semana":[3,2]}').first()).toBeVisible();
});

test('PF-02 · Contraseña de menos de 12 caracteres se rechaza', async ({ browser }) => {
  const page = await contexto(browser);
  await page.goto('/solicitar-cuenta');
  await page.getByLabel('Nombre completo').fill('Persona de Prueba');
  await page.getByLabel('Correo electrónico').fill('nueva.persona@espaciocomun.test');
  await page.getByLabel('Torre y departamento').selectOption({ index: 3 });
  await page.getByLabel(/Contraseña/).fill('corta123');
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Enviar solicitud' }).click();
  await expect(page.getByRole('alert')).toContainText('al menos 12 caracteres');
});

test('PS-04 · Control de acceso por rol: «Acceso denegado (403)»', async ({ browser }) => {
  const residente = await contexto(browser, 'residente');
  await residente.goto('/admin/reglas');
  await expect(residente.getByRole('heading', { name: 'Acceso denegado (403)' })).toBeVisible();
  const comite = await contexto(browser, 'comite');
  await comite.goto('/admin/validar');
  await expect(comite.getByRole('heading', { name: 'Acceso denegado (403)' })).toBeVisible();
  const r = await comite.request.get('/api/usuarios?estado=pendiente');
  expect(r.status()).toBe(403);
});

test('Adaptabilidad · 12 pantallas en 360, 390, 768 y 1280 px sin desplazamiento horizontal', async ({ browser }) => {
  const sala = await idEspacio(await contexto(browser, 'residente'), 'Sala multiuso');
  const inicio = new Date(Date.now() + 3 * 86_400_000);
  const dia = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Santiago' }).format(inicio);
  const pantallas: [string, Perfil | undefined, string][] = [
    ['Inicio de sesión', undefined, '/ingresar'],
    ['Solicitar cuenta', undefined, '/solicitar-cuenta'],
    ['Catálogo de espacios', 'residente', '/espacios'],
    ['Calendario del espacio', 'residente', `/espacios/${sala}?dia=${dia}`],
    ['Confirmar reserva', 'residente', `/reservar?espacio=${sala}&inicio=${encodeURIComponent(`${dia}T10:00:00-03:00`)}`],
    ['Mis reservas', 'residente', '/mis-reservas'],
    ['Mis datos', 'residente', '/mis-datos'],
    ['Agenda de conserjería', 'conserje', '/agenda'],
    ['Validar residentes', 'admin', '/admin/validar'],
    ['Reglas de uso', 'admin', '/admin/reglas'],
    ['Reportes', 'comite', '/reportes'],
    ['Acceso denegado (403)', 'residente', '/admin/validar'],
  ];
  const resultados: string[] = [];
  for (const [nombre, perfil, ruta] of pantallas) {
    const page = await contexto(browser, perfil);
    for (const ancho of [360, 390, 768, 1280]) {
      await page.setViewportSize({ width: ancho, height: 800 });
      await page.goto(ruta);
      await page.waitForLoadState('networkidle');
      const { contenido, ventana } = await page.evaluate(() => ({
        contenido: document.documentElement.scrollWidth, ventana: window.innerWidth }));
      if (contenido > ventana) resultados.push(`${nombre} a ${ancho} px: ${contenido} > ${ventana}`);
    }
    await page.context().close();
  }
  expect(resultados, resultados.join('\n')).toEqual([]);
});

test('PS-05 · Tras 5 intentos fallidos la cuenta queda bloqueada 15 minutos', async ({ browser }) => {
  test.setTimeout(150_000);
  await new Promise((r) => setTimeout(r, 61_000));  // ventana del límite de 10 intentos por minuto por IP
  const page = await contexto(browser);
  await page.goto('/ingresar');
  for (let i = 0; i < 6; i++) {
    await page.getByLabel('Correo').fill('camila.soto@espaciocomun.test');
    await page.getByLabel('Contraseña').fill('contraseña equivocada');
    await page.getByRole('button', { name: 'Ingresar' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
  }
  await expect(page.getByRole('alert')).toContainText(/bloquead/);
  await expect(page.getByRole('alert')).toContainText('minutos');
});

test('PS-06 · Doble factor: un código erróneo se rechaza y uno válido da acceso al administrador', async ({ browser }) => {
  const page = await contexto(browser);
  await page.goto('/ingresar');
  await page.getByLabel('Correo').fill('admin@espaciocomun.test');
  await page.getByLabel('Contraseña').fill('Admin-Prueba-2026!');
  await page.getByRole('button', { name: 'Ingresar' }).click();
  await page.getByLabel('Código de doble factor').fill(totp() === '000000' ? '111111' : '000000');
  await page.getByRole('button', { name: 'Verificar' }).click();
  await expect(page.getByRole('alert')).toContainText('no es correcto');
  await page.getByLabel('Código de doble factor').fill(totp());
  await page.getByRole('button', { name: 'Verificar' }).click();
  await expect(page).toHaveURL(/\/admin\/validar/);
  sql("UPDATE usuario SET intentos_fallidos = 0 WHERE correo = 'admin@espaciocomun.test'");
});
