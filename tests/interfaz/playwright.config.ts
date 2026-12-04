import { defineConfig } from '@playwright/test';

/** Pruebas automatizadas de interfaz (Informe Unidad 2, sección 3.8.4) contra el ambiente local
 *  levantado con Docker Compose y los datos de ejemplo (python -m app.cli datos-ejemplo). */
export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  timeout: 120_000,
  workers: 1,
  fullyParallel: false,
  reporter: [['list']],
  globalSetup: './preparacion.ts',
  use: {
    baseURL: process.env.URL_APP ?? 'http://localhost:8080',
    viewport: { width: 390, height: 844 },   // celular de 390 píxeles
    locale: 'es-CL',
    timezoneId: 'America/Santiago',
  },
});
