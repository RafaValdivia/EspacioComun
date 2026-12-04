# Trazabilidad entre los informes y la aplicación

Cada fila cita el elemento del informe y dónde quedó implementado o verificado. «U1» es el
Informe de Diagnóstico y «U2» el Informe de Diseño de la Solución.

## Informe de Diagnóstico, versión 2

| Sección o tabla nueva de la versión 2 | Implementación | Verificación |
|---|---|---|
| 3.5.5 Roles, privilegios y creación de cuentas: el residente se registra y queda «Pendiente»; el personal lo crea el equipo técnico con el rol asignado en el servidor | `POST /auth/registro` (solo crea residentes), `python -m app.cli crear-usuario --rol ...`, `PATCH /usuarios/{id}/validar` y `/desactivar` | `test_hu04_registro...`, `test_hu04_rechazo...`, `test_pi13_nadie_elige_su_rol_al_registrarse` |
| Ciclo de vida: pendiente, activa, rechazada, bloqueo temporal y desactivada | `servicios/cuentas.py`, `servicios/administracion.py` | PS-05, `test_desactivar_cuenta...` |
| Permisos por función y rol | `requiere_rol(...)` en cada endpoint (misma matriz que la tabla 32 de U2) | PI-08, PS-04 |
| 3.5.6 Políticas de autenticación, sesión y autorización | Ver la sección «Seguridad» más abajo | Pruebas PS y PI de la API e interfaz |
| Nuevos riesgos: otro rol o departamento, robo de sesión, CSRF, fuerza bruta, archivos maliciosos y correos falsos | Autorización por rol y propietario, cookies y expiración, token anti-CSRF y origen, límite por IP, verificación de fotos, pie de correo | PS-03, PS-04, PS-05, `test_pi06...` (foto .gif rechazada) |
| RF01 con las cuentas del personal | `app/cli.py` | Revisión manual |
| Diccionario de datos: `intentos_fallidos`, `bloqueado_hasta`, `totp_activo`, `totp_secreto_cifrado` y entidad `sesion` | `db/schema.sql` y `db/schema_cambios_v2_2.sql` | Escenarios del esquema |
| PI09 a PI13 | PI09 = PS-05, PI10 = PS-06, PI11 = PS-03, PI12 = PS-04/PF-03, PI13 = rol rechazado al registrarse | `tests/integracion/test_api.py` y `tests/interfaz` |

## Requerimientos funcionales (U1, tabla 10)

| ID | Requerimiento | Implementación | Verificación |
|---|---|---|---|
| RF01 | Registrar residentes y vincularlos a su departamento, con validación del administrador, y crear las cuentas del personal con su rol asignado en el servidor (versión 2) | `POST /auth/registro`, `PATCH /usuarios/{id}/validar`; pantallas Solicitar cuenta y Validar residentes | `test_hu04_registro_pendiente_validacion_y_activacion` |
| RF02 | Iniciar sesión, cerrar sesión y recuperar la contraseña | `/auth/login`, `/auth/logout`, `/auth/recuperar`, `/auth/restablecer` | `test_recuperar_contrasena_con_enlace_de_un_solo_uso`, PS-05, PS-06 |
| RF03 | Catálogo con fotos, capacidad, horarios y reglas | `GET /espacios`; pantalla Catálogo | Playwright (adaptabilidad) |
| RF04 | Disponibilidad en un calendario | `GET /espacios/{id}/disponibilidad`; vista por día y por semana | PI-01, PI-02, PI-04 |
| RF05 | Reserva por bloque, por el residente o por conserjería en su nombre | `POST /reservas` (residente o conserje con `departamento_id`) | `test_hu02_reserva_presencial_por_conserjeria` |
| RF06 | Impedir reservas superpuestas | Restricción `reserva_sin_solape` + transacción | Escenarios 3 y 27, PI-02, PI-05 |
| RF07 | Cancelar dentro del plazo | `PATCH /reservas/{id}/cancelar` | PI-05 (API), PI-06 (interfaz), PF-03 |
| RF08 | Confirmación y recordatorio por correo | `servicios/correo.py`, tarea `/tareas/recordatorios` | `test_hu07_recordatorio_24_horas_antes` |
| RF09 | Configurar espacios, bloques horarios y reglas | `POST/PUT /espacios`, `PUT /espacios/{id}/reglas`; pantallas Espacios y Reglas de uso | PI-04 (API), PI-08 |
| RF10 | Bloquear por mantención o evento | `POST/DELETE /bloqueos`, función `crear_bloqueo()` | Escenarios 28 y 29, `test_pi07_bloqueo...` |
| RF11 | Agenda del día y registro de entrega, devolución y daños | `/agenda`, `/reservas/{id}/entrega`, `/devolucion`, `/fotos` | PI-06 (API), PI-07 (interfaz) |
| RF12 | Reportes de uso, cancelaciones e inasistencias | `GET /reportes`, `GET /reportes/csv`; pantalla Reportes | `test_hu08_reportes_agregados_y_csv` |

## Requerimientos no funcionales (U1, tabla 11)

| ID | Implementación | Observación |
|---|---|---|
| RNF01 | HTTPS terminado por Cloud Run; cabecera HSTS en la API y en nginx | En el ambiente local se usa http://localhost |
| RNF02 | Argon2id (`seguridad/contrasenas.py`), mínimo 12 caracteres, bloqueo de 15 minutos tras 5 intentos, TOTP obligatorio para el administrador | PS-05, PS-06 |
| RNF03 | Roles en el servidor (`requiere_rol`) y tabla `auditoria` | PI-08, `test_pi07...` |
| RNF04 | El residente solo ve «Reservado», sin nombre ni departamento | PI-02 (API e interfaz) |
| RNF05 | Consulta con el índice GiST de `reserva_sin_solape` (escenario 13) y caché de 3 s | Prueba con k6 planificada (tabla 43) |
| RNF06 | Catálogo → calendario → confirmar (3 pasos) | PI-01 |
| RNF07 | Colores, contrastes, tipografía, foco visible y botones de 40 px de la tabla 22; estados con texto | Revisión con lector de pantalla pendiente con usuarios reales |
| RNF08 | PWA estándar, sin funciones exclusivas de un navegador | Probado en Chromium |
| RNF09 | Respaldo diario por 30 días de Cloud SQL y monitoreo del proveedor | Configuración de la nube, no del código |
| RNF10 | Transacción + restricción de exclusión + bloqueo de la fila del departamento | `test_pi02_reservas_simultaneas_del_mismo_bloque` (50 solicitudes), escenario 27 |
| RNF11 | Modelos Pydantic, consultas parametrizadas, Bandit, Semgrep, ZAP | Bandit y pip-audit sin hallazgos |
| RNF12 | pytest con cobertura | 88 % (mínimo 70 %) |

## Historias de usuario y criterios de aceptación (U1, tablas 16 a 24; U2, tabla 7)

| Historia | Criterios | Dónde |
|---|---|---|
| HU01 | 1 colores y texto · 2 día/semana sin perder espacio ni fecha · 3 «Reservado» sin nombre · 4 «Bloqueado» con motivo y no seleccionable | `paginas/calendario.ts`, `servicios/reservas.py::disponibilidad` |
| HU02 | 1 confirmada, en «Mis reservas» y correo · 2 bloque tomado con sugerencias · 3 límite semanal · 4 rango de anticipación · 5 reserva por conserjería a nombre del departamento | `servicios/reservas.py::reservar`, `paginas/confirmar.ts` |
| HU03 | 1 reglas guardadas y visibles · 2 solo reservas nuevas (`vigente_desde`) · 3 bloqueo con aviso por correo · 4 auditoría · 5 dato inválido | `servicios/administracion.py`, `paginas/admin-reglas.ts` |
| HU04 | 1 «Pendiente» con consentimiento · 2 activación y correo · 3 contraseña débil · 4 bloqueo de 15 min y aviso · 5 ver, corregir y pedir eliminación | `servicios/cuentas.py`, `paginas/mis-datos.ts` |
| HU05 | 1 cancelación a tiempo y correo · 2 fuera de plazo, sugiere contactar a la administración · 3 inasistencia al cierre del bloque | `servicios/reservas.py::cancelar`, tarea `/tareas/inasistencias` |
| HU06 | 1 agenda por hora · 2 entrega con hora y conserje · 3 daño con foto opcional y aviso al administrador · 4 reserva presencial con las mismas reglas | `servicios/conserjeria.py`, `paginas/agenda.ts` |
| HU07 | 1 correo 24 h antes con enlace · 2 no a canceladas · 3 sin duplicar si se creó con menos de 24 h | tarea `/tareas/recordatorios`, `paginas/cancelar-enlace.ts` |
| HU08 | 1 totales y horarios de mayor demanda por espacio y período · 2 CSV · 3 comité con datos agregados | `servicios/reportes.py`, `paginas/reportes.ts` |
| HU09 | 1 orden de llegada · 2 aviso al liberarse, 2 horas para confirmar · 3 sin confirmación pasa a la siguiente; límite semanal también aplica | `servicios/reservas.py` (lista de espera), tarea `/tareas/lista-espera` |
| HU10 | *Won't*: queda fuera de esta versión | No implementada |

## Cambios por retroalimentación (U2, tabla 25)

| N.° | Cambio | Dónde |
|---|---|---|
| 1 | «Libre · Toca para reservar» y «No disponible: se reserva con 24 h de anticipación» | Calendario |
| 2 | «Te quedan N de M reservas de este espacio en esa semana» | Calendario y Confirmar reserva |
| 3 | Confirmación antes de rechazar una solicitud | Validar residentes |
| 4 | Aviso del orden de registro y ayuda en los botones desactivados | Agenda del día |
| 5 | Comparación entre períodos (postergado a HU08) | Reportes |

## Seguridad (U2, tablas 31 a 35)

| Política | Implementación |
|---|---|
| Contraseña 12 a 64, frases, listas filtradas, sin composición forzada | `seguridad/contrasenas.py`, `contrasenas_filtradas.txt` (reemplazar por una lista completa antes del piloto) |
| Bloqueo por intentos y 10 intentos por minuto por IP | `servicios/cuentas.py`, `seguridad/middleware.py` (429) |
| Doble factor: obligatorio administrador, recomendado comité, opcional residentes y conserjes | `seguridad/tokens.py`, Mis datos |
| Recuperación: un solo uso, 30 minutos, mismo mensaje | `token_un_uso`, `/auth/recuperar` |
| Sesión: cookie HttpOnly, Secure, SameSite=Strict; 30 min de inactividad; se invalida al salir o cambiar la contraseña; el conserje sale al cambiar de turno | `seguridad/autorizacion.py`, tabla `sesion`, `TURNOS_CONSERJERIA` |
| Enlace de cancelación del correo | `POST /reservas/enlace` solo abre la confirmación |
| Reautenticación de 15 minutos para cambiar reglas, validar cuentas, desactivar y exportar | `exigir_reautenticacion`, ventana «Confirma tu identidad» |
| Matriz de permisos (tabla 32) | Cada endpoint declara `requiere_rol(...)`; todo se deniega por defecto |
| Mínimo privilegio en la base | Rol `espaciocomun_app` (escenarios 24 a 26) |
| Cuentas que dejan el condominio | `PATCH /usuarios/{id}/desactivar`: reservas futuras canceladas e historial anonimizado |
| Amenazas A01 a A10, CSRF, DoS, ingeniería social, pérdida y exposición de datos | Tabla 34 cubierta por middleware, validación, auditoría, alertas por correo, CSP, caché del calendario y pie de correo «nunca pedimos tu contraseña» |
| ECS-01 a ECS-13 | Pydantic, SQL parametrizado, salida como texto, Argon2id, `requiere_rol`, CSRF, errores con código de seguimiento, cifrado del secreto TOTP, secretos en variables de entorno, versiones fijadas, auditoría, fotos verificadas y renombradas, CI |

## Elementos que no son código

* Levantamiento de datos, Design Thinking, eventos de Scrum, tablero en GitHub Projects y cronograma
  (U1 sección 3.3; U2 sección 3.3): son actividades del equipo.
* SPF, DKIM y DMARC del dominio, rama principal protegida, cuentas de Google Cloud y respaldos:
  configuración del proveedor y de GitHub, descrita en `.github/workflows/despliegue.yml`.
* Prueba de usabilidad con usuarios reales (SUS) y prueba de carga con k6: quedan para el ambiente
  de prueba y el piloto, como indica la tabla 44.

## Implementación necesaria que el informe no detalla

* `db/schema_cambios_v2_2.sql`: tablas `sesion`, `token_un_uso`, `lista_espera` (nombrada en HU09) y
  `reserva_contador`, y columnas para el secreto TOTP cifrado, la solicitud de eliminación y el
  recordatorio enviado. Las 8 tablas del modelo no cambian.
* Endpoints de apoyo: `GET /auth/departamentos` (elegir torre y departamento al registrarse),
  `/lista-espera` (HU09), `/tareas/*` (planificador del proveedor), `GET /danos` (el administrador
  revisa el daño, figura 6) y `/archivos/*` (URL firmada del almacenamiento local).
* Bloqueos: el mockup muestra «Editar»; la matriz de permisos define crear y eliminar, y así quedó.
* Comandos `app.cli` para cargar el listado de departamentos y crear las cuentas del personal.
* Mailpit y almacenamiento local de fotos solo para el ambiente de desarrollo.
