export type Rol = 'residente' | 'conserje' | 'administrador' | 'comite';

export interface Usuario {
  id: string;
  nombre: string;
  correo: string;
  telefono: string | null;
  rol: Rol;
  tipo_residente: 'propietario' | 'arrendatario' | null;
  consentimiento_en: string;
  totp_activo: boolean;
  eliminacion_solicitada_en: string | null;
  torre: string | null;
  numero: string | null;
}

export interface Regla {
  hora_inicio: string;
  hora_fin: string;
  duracion_bloque_min: number;
  anticipacion_min_horas: number;
  anticipacion_max_dias: number;
  max_reservas_semana: number;
  plazo_cancelacion_horas: number;
  vigente_desde?: string;
}

export interface Espacio extends Partial<Regla> {
  id: string;
  nombre: string;
  tipo: 'cancha' | 'quincho' | 'sala' | 'piscina' | 'azotea';
  capacidad: number;
  descripcion: string | null;
  foto_url: string | null;
  activo: boolean;
}

export type EstadoBloque = 'libre' | 'propia' | 'reservado' | 'bloqueado' | 'pasado'
  | 'anticipacion_minima' | 'anticipacion_maxima';

export interface Bloque {
  inicio: string;
  fin: string;
  estado: EstadoBloque;
  motivo?: string;
  codigo?: string;
  reserva_id?: string;
  departamento?: string;
  lista_espera?: string | null;
}

export interface Disponibilidad {
  espacio: Espacio;
  regla: Regla;
  dias: { fecha: string; bloques: Bloque[] }[];
  semanas: { inicio: string; usadas: number; maximo: number }[];
}

export interface Reserva {
  id: string;
  codigo: string;
  espacio_id: string;
  espacio: string;
  departamento: string;
  inicio: string;
  fin: string;
  estado: 'confirmada' | 'cancelada' | 'usada' | 'inasistencia';
  creada_por: 'residente' | 'conserje';
  puede_cancelar?: boolean;
  plazo_cancelacion_horas?: number;
}

export interface EntradaListaEspera {
  id: string;
  espacio: string;
  inicio: string;
  fin: string;
  estado: 'en_espera' | 'notificada' | 'asignada' | 'vencida';
  plazo_hasta: string | null;
  posicion: number;
}

export interface Departamento { id: string; torre: string | null; numero: string; }

export interface ErrorApi { mensaje: string; codigo: string; sugerencias?: { inicio: string; fin: string }[]; }
