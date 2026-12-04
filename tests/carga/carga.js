// Prueba de carga con k6 (Informe Unidad 2, tabla 43). Se ejecuta en el ambiente de prueba:
//   k6 run -e URL=https://prueba.espaciocomun.cl -e ESPACIO=<uuid> -e FECHA=2027-01-10 \
//          -e CORREO_CONSERJE=... -e CLAVE_CONSERJE=... tests/carga/carga.js
import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const URL = __ENV.URL || 'http://localhost:8080';
const API = `${URL}/api`;
const confirmadas = new Counter('reservas_confirmadas');
const rechazadas = new Counter('reservas_rechazadas_controladas');
const bloqueadasPorLimite = new Counter('respuestas_429');

export const options = {
  scenarios: {
    // RNF05: consulta de disponibilidad, 50 usuarios virtuales durante 5 minutos
    disponibilidad: { executor: 'constant-vus', vus: 50, duration: '5m', exec: 'disponibilidad' },
    // RNF10: 50 solicitudes al mismo tiempo sobre el mismo bloque
    reserva_simultanea: { executor: 'per-vu-iterations', vus: 50, iterations: 1, exec: 'reservar', startTime: '5m10s' },
    // A07: 200 intentos de inicio de sesión por minuto desde una IP
    login_bajo_ataque: { executor: 'constant-arrival-rate', rate: 200, timeUnit: '1m', duration: '1m',
                         preAllocatedVUs: 20, exec: 'ataque', startTime: '5m30s' },
  },
  thresholds: {
    'http_req_duration{scenario:disponibilidad}': ['p(95)<2000'],
    'http_req_failed{scenario:disponibilidad}': ['rate<0.01'],
    reservas_confirmadas: ['count==1'],
    reservas_rechazadas_controladas: ['count==49'],
    respuestas_429: ['count>0'],
  },
};

function cabeceras(sesion) {
  return { 'Content-Type': 'application/json', Origin: URL, 'X-XSRF-TOKEN': sesion.csrf,
           Cookie: `ec_sesion=${sesion.token}; XSRF-TOKEN=${sesion.csrf}` };
}

export function setup() {
  const r = http.post(`${API}/auth/login`, JSON.stringify({ correo: __ENV.CORREO_CONSERJE, contrasena: __ENV.CLAVE_CONSERJE }),
                      { headers: { 'Content-Type': 'application/json', Origin: URL } });
  const sesion = { token: r.cookies.ec_sesion[0].value, csrf: r.cookies['XSRF-TOKEN'][0].value };
  const deps = http.get(`${API}/auth/departamentos`).json().slice(0, 50).map((d) => d.id);
  return { sesion, deps };
}

export function disponibilidad(datos) {
  const r = http.get(`${API}/espacios/${__ENV.ESPACIO}/disponibilidad?desde=${__ENV.FECHA}`, { headers: cabeceras(datos.sesion) });
  check(r, { 'responde 200': (res) => res.status === 200 });
}

export function reservar(datos) {
  const cuerpo = { espacio_id: __ENV.ESPACIO, inicio: __ENV.INICIO, departamento_id: datos.deps[__VU - 1] };
  const r = http.post(`${API}/reservas`, JSON.stringify(cuerpo), { headers: cabeceras(datos.sesion) });
  if (r.status === 201) confirmadas.add(1);
  else if (r.status === 409) rechazadas.add(1);
}

export function ataque() {
  const r = http.post(`${API}/auth/login`, JSON.stringify({ correo: 'nadie@ejemplo.cl', contrasena: 'x'.repeat(12) }),
                      { headers: { 'Content-Type': 'application/json', Origin: URL } });
  if (r.status === 429) bloqueadasPorLimite.add(1);
}
