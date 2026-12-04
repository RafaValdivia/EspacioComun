/** Fechas en la hora de Chile (America/Santiago), sin depender de la zona del dispositivo. */
export const ZONA = 'America/Santiago';

const fechaLarga = new Intl.DateTimeFormat('es-CL', { timeZone: ZONA, weekday: 'long', day: 'numeric', month: 'long' });
const fechaCorta = new Intl.DateTimeFormat('es-CL', { timeZone: ZONA, weekday: 'short', day: 'numeric', month: 'short' });
const hora = new Intl.DateTimeFormat('es-CL', { timeZone: ZONA, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const fechaHora = new Intl.DateTimeFormat('es-CL', {
  timeZone: ZONA, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const partes = new Intl.DateTimeFormat('en-CA', { timeZone: ZONA, year: 'numeric', month: '2-digit', day: '2-digit' });

const mayuscula = (t: string): string => t.charAt(0).toUpperCase() + t.slice(1);

export const textoFecha = (iso: string): string => mayuscula(fechaLarga.format(new Date(iso)));
export const textoFechaCorta = (iso: string): string => mayuscula(fechaCorta.format(new Date(iso)));
export const textoHora = (iso: string): string => hora.format(new Date(iso));
export const textoFechaHora = (iso: string): string => fechaHora.format(new Date(iso));
export const textoHorario = (inicio: string, fin: string): string => `${textoHora(inicio)} – ${textoHora(fin)}`;

/** Fecha de hoy en Chile como AAAA-MM-DD. */
export const hoy = (): string => partes.format(new Date());

/** Suma días a una fecha AAAA-MM-DD (calendario, no 24 horas). */
export function sumarDias(fecha: string, dias: number): string {
  const [a, m, d] = fecha.split('-').map(Number);
  const f = new Date(Date.UTC(a, m - 1, d + dias));
  return f.toISOString().slice(0, 10);
}

/** Lunes de la semana de una fecha AAAA-MM-DD. */
export function lunesDe(fecha: string): string {
  const [a, m, d] = fecha.split('-').map(Number);
  const dia = new Date(Date.UTC(a, m - 1, d)).getUTCDay();
  return sumarDias(fecha, -((dia + 6) % 7));
}

export const textoDiaDeFecha = (fecha: string): string => textoFecha(`${fecha}T12:00:00-03:00`);

/** Desfase de Chile para un instante, por ejemplo "-03:00". */
function desfase(instante: Date): string {
  const nombre = new Intl.DateTimeFormat('en-US', { timeZone: ZONA, timeZoneName: 'longOffset' })
    .formatToParts(instante).find((p) => p.type === 'timeZoneName')?.value ?? 'GMT-03:00';
  const valor = nombre.replace('GMT', '');
  return valor === '' ? '+00:00' : valor;
}

/** Convierte una fecha y hora de Chile ("2027-01-10", "13:00") en ISO con zona horaria. */
export function isoChile(fecha: string, horaLocal: string): string {
  const base = `${fecha}T${horaLocal}:00`;
  let iso = `${base}${desfase(new Date(`${base}Z`))}`;
  iso = `${base}${desfase(new Date(iso))}`; // segunda pasada por si cambia el horario ese día
  return iso;
}
