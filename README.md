# EspacioComún

Aplicación web progresiva (PWA) para reservar canchas, azotea, quinchos, sala multiuso y piscina de
temporada en un condominio. Implementa el diseño del *Informe de Diagnóstico* (Unidad 1) y del
*Informe de Diseño de la Solución* (Unidad 2) del Proyecto Integrado.

| Capa | Tecnología (tabla 17 del informe) |
|---|---|
| Frontend | Angular 22 (TypeScript), PWA con *service worker* y manifiesto |
| API | FastAPI (Python 3.12), Pydantic, SQLAlchemy + psycopg 3, Alembic |
| Base de datos | PostgreSQL 16 con restricción de exclusión, disparador de bloqueos y rol de mínimo privilegio |
| Seguridad | Argon2id, TOTP de 6 dígitos, cookies HttpOnly/Secure/SameSite=Strict, token anti-CSRF, CSP |
| Infraestructura | Docker, Docker Compose (local), GitHub Actions, Google Cloud (Cloud Run, Cloud SQL, Cloud Storage) |

El alcance es el del informe: el PMV (HU01 a HU07) y el sprint 4 (HU08 y HU09). **HU10, pago en
línea de la garantía, no se implementa** porque el informe la clasifica como *Won't*.

## Levantar el ambiente local

Requisitos: Docker Desktop.

```powershell
Copy-Item .env.ejemplo .env      # y reemplaza cada valor "reemplazar" (ver comentarios del archivo)
```

```powershell
docker compose up -d --build
```

```powershell
docker compose exec api python -m app.cli datos-ejemplo
```

| Servicio | Dirección |
|---|---|
| Aplicación | http://localhost:8080 |
| Documentación de la API (solo fuera de producción) | http://localhost:8080/api/docs |
| Correos enviados (Mailpit, solo desarrollo) | http://localhost:8025 |

Las cuentas y contraseñas de prueba están en [backend/app/datos_ejemplo.py](backend/app/datos_ejemplo.py)
(residente, conserje, administrador y comité). El administrador usa doble factor; el secreto TOTP de
prueba está en el mismo archivo para cargarlo en una aplicación autenticadora.

### Operación (sin pantallas, según el informe)

```powershell
docker compose exec api python -m app.cli importar-departamentos /ruta/listado.csv
```

```powershell
docker compose exec api python -m app.cli crear-usuario --rol conserje --nombre "Juan Pérez" --correo conserje@condominio.cl
```

El listado de departamentos lo entrega la administración (supuesto de la sección 3.1.3) y el rol lo
asigna el servidor (sección 3.7.1): nadie elige su rol al registrarse.

## Pruebas

| Prueba (tabla 37) | Cómo se ejecuta | Resultado en este ambiente |
|---|---|---|
| Unitarias de reglas (PU-01 a PU-10) y API (PI, PF, PS) | `docker compose --profile pruebas run --rm pruebas` | 48 de 48, cobertura 88 % (≥ 70 %, RNF12) |
| Esquema, escenarios 1 a 26 | `docker compose exec -T db psql -U postgres -d espaciocomun -f /db/pruebas_schema.sql` | 26 de 26 |
| Esquema, escenarios 28 a 31 | `... -f /db/pruebas_schema_v2_1.sql` | 5 de 5 casos |
| Concurrencia, escenario 27 | `powershell -File db/prueba_concurrencia.ps1` | Cumple: 1 reserva confirmada |
| Interfaz (Playwright, 390 px) | `cd tests/interfaz; npm ci; npx playwright test` | 13 de 13 (incluye 48 combinaciones de adaptabilidad) |
| Análisis estático | `bandit -r backend/app`, `pip-audit`, `npm run lint` | Sin hallazgos |
| Semgrep, OWASP ZAP baseline | GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) | No ejecutados localmente |
| Carga (k6) | [tests/carga/carga.js](tests/carga/carga.js) en el ambiente de prueba | No ejecutada (requiere ambiente de prueba) |

## Estructura

```
espaciocomun/
├── frontend/            # PWA en Angular (pantallas por rol, guía de estilo de la tabla 22)
├── backend/             # API en FastAPI
│   └── app/{api, servicios, dominio/reglas.py, repositorios, seguridad}
├── db/                  # schema.sql (v2), schema_cambios_v2_1.sql, schema_cambios_v2_2.sql y pruebas
├── tests/               # unitarias, integración, interfaz y carga
└── .github/workflows/   # integración continua y despliegue
```

La correspondencia entre cada requerimiento, historia, criterio, política y prueba del informe y el
código está en [docs/trazabilidad.md](docs/trazabilidad.md).
