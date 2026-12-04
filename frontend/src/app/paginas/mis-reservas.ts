import { Component, inject, OnInit, signal } from '@angular/core';
import { textoFechaCorta, textoFechaHora, textoHorario } from '../nucleo/fechas';
import { EntradaListaEspera, Reserva } from '../nucleo/modelos';
import { Api, Dialogos, errorApi } from '../nucleo/servicios';

export const ESTADOS: Record<string, string> = {
  confirmada: 'Confirmada', cancelada: 'Cancelada', usada: 'Usada', inasistencia: 'Inasistencia',
  en_espera: 'En espera', notificada: 'Se liberó', asignada: 'Asignada', vencida: 'Vencida',
};

/** HU05 · Cancelar una reserva dentro del plazo y HU09 · lista de espera. Historial del departamento. */
@Component({
  selector: 'app-mis-reservas',
  template: `
    <h1>Mis reservas</h1>
    @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    @for (r of reservas(); track r.id) {
      <article class="tarjeta">
        <div class="cabecera">
          <h2>{{ r.espacio }}</h2>
          <span class="estado" [class]="'estado ' + r.estado">{{ estados[r.estado] }}</span>
        </div>
        <p class="ayuda">{{ fechaCorta(r.inicio) }} · {{ horario(r.inicio, r.fin) }} · Código {{ r.codigo }}
          @if (r.creada_por === 'conserje') { · creada por conserjería }</p>
        @if (r.puede_cancelar) {
          <button type="button" class="secundario ancho" (click)="cancelar(r)">Cancelar reserva</button>
        } @else if (r.estado === 'confirmada') {
          <p class="ayuda">Fuera de plazo: se cancela hasta {{ r.plazo_cancelacion_horas }} h antes.
            Contacta a la administración, que puede liberar el bloque.</p>
        }
      </article>
    } @empty {
      <p class="ayuda">Aún no tienes reservas.</p>
    }
    <p class="ayuda">Puedes cancelar hasta el plazo de cada espacio (por defecto, 24 horas antes del inicio).</p>

    <h2>Lista de espera</h2>
    @for (e of espera(); track e.id) {
      <article class="tarjeta">
        <div class="cabecera">
          <h3>{{ e.espacio }}</h3>
          <span class="estado" [class]="'estado ' + e.estado">{{ estados[e.estado] }}</span>
        </div>
        <p class="ayuda">{{ fechaCorta(e.inicio) }} · {{ horario(e.inicio, e.fin) }}
          @if (e.estado === 'en_espera') { · lugar {{ e.posicion }} en la lista }</p>
        @if (e.estado === 'notificada' && e.plazo_hasta) {
          <p>El bloque se liberó. Tienes hasta el {{ fechaHora(e.plazo_hasta) }} para confirmarlo.</p>
          <button type="button" (click)="confirmar(e)">Confirmar el bloque</button>
        }
      </article>
    } @empty {
      <p class="ayuda">No estás en ninguna lista de espera. Puedes anotarte tocando un bloque «Reservado» del calendario.</p>
    }
  `,
  styles: `
    .cabecera { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
    h2, h3 { margin: 0 0 4px; } .ancho { width: 100%; }
  `,
})
export class MisReservas implements OnInit {
  private api = inject(Api);
  private dialogos = inject(Dialogos);
  protected reservas = signal<Reserva[]>([]);
  protected espera = signal<EntradaListaEspera[]>([]);
  protected mensaje = signal('');
  protected error = signal('');
  protected estados = ESTADOS;
  protected fechaCorta = textoFechaCorta;
  protected fechaHora = textoFechaHora;
  protected horario = textoHorario;

  ngOnInit(): Promise<void> {
    return this.cargar();
  }

  private async cargar(): Promise<void> {
    try {
      const [r, e] = await Promise.all([this.api.get<Reserva[]>('/reservas/mias'),
        this.api.get<EntradaListaEspera[]>('/lista-espera/mias')]);
      this.reservas.set(r);
      this.espera.set(e);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async cancelar(r: Reserva): Promise<void> {
    const ok = await this.dialogos.confirmar('Cancelar reserva',
      `¿Cancelar la reserva ${r.codigo} de ${r.espacio} (${textoFechaCorta(r.inicio)}, ${textoHorario(r.inicio, r.fin)})? ` +
      'El bloque quedará libre para otros vecinos.', 'Sí, cancelar');
    if (!ok) return;
    try {
      this.mensaje.set((await this.api.patch<{ mensaje: string }>(`/reservas/${r.id}/cancelar`)).mensaje);
      this.error.set('');
      await this.cargar();
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async confirmar(e: EntradaListaEspera): Promise<void> {
    try {
      const r = await this.api.post<Reserva>(`/lista-espera/${e.id}/confirmar`);
      this.mensaje.set(`Reserva confirmada: ${r.codigo}. Te enviamos un correo de confirmación.`);
      this.error.set('');
    } catch (err) {
      this.error.set(errorApi(err).mensaje);
    }
    await this.cargar();
  }
}
