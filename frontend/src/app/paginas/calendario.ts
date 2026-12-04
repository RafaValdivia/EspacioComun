import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { hoy, lunesDe, sumarDias, textoDiaDeFecha, textoHorario } from '../nucleo/fechas';
import { Bloque, Disponibilidad } from '../nucleo/modelos';
import { Api, Dialogos, errorApi, Sesion } from '../nucleo/servicios';
import { textoDuracion } from './catalogo';

/** HU01 · Ver disponibilidad: bloques libres, reservados y bloqueados con color y texto (no solo color). */
@Component({
  selector: 'app-calendario',
  imports: [FormsModule, RouterLink],
  template: `
    @if (datos(); as d) {
      <h1>{{ d.espacio.nombre }}</h1>
      <div class="controles">
        <a class="boton secundario" [routerLink]="presencial() ? '/reserva-presencial' : '/espacios'">← Volver</a>
        <div class="segmentos" role="group" aria-label="Vista del calendario">
          <button type="button" [class.secundario]="vista() !== 'dia'" [attr.aria-pressed]="vista() === 'dia'" (click)="cambiarVista('dia')">Día</button>
          <button type="button" [class.secundario]="vista() !== 'semana'" [attr.aria-pressed]="vista() === 'semana'" (click)="cambiarVista('semana')">Semana</button>
        </div>
      </div>
      <div class="navegacion">
        <button type="button" class="secundario" (click)="mover(-1)" aria-label="Anterior">&lt;</button>
        <label class="visualmente-oculto" for="fecha">Fecha</label>
        <input id="fecha" type="date" [ngModel]="fecha()" (ngModelChange)="irA($event)" [min]="hoyTexto">
        <button type="button" class="secundario" (click)="mover(1)" aria-label="Siguiente">&gt;</button>
      </div>
      <p class="titulo-fecha" aria-live="polite">{{ tituloFecha() }}</p>

      <p class="ayuda">Reglas: bloques de {{ duracion(d.regla.duracion_bloque_min) }}, máximo {{ d.regla.max_reservas_semana }}
        reservas por semana, cancelar hasta {{ d.regla.plazo_cancelacion_horas }} h antes.
        <button type="button" class="texto" (click)="verReglas.set(!verReglas())" [attr.aria-expanded]="verReglas()">Ver reglas del espacio</button></p>
      @if (verReglas()) {
        <ul class="tarjeta reglas">
          <li>Horario: {{ d.regla.hora_inicio.slice(0, 5) }} a {{ d.regla.hora_fin.slice(0, 5) }}</li>
          <li>Duración del bloque: {{ d.regla.duracion_bloque_min }} minutos</li>
          <li>Se reserva desde {{ d.regla.anticipacion_max_dias }} días antes hasta {{ d.regla.anticipacion_min_horas }} horas antes del inicio</li>
          <li>Máximo {{ d.regla.max_reservas_semana }} reservas por departamento a la semana</li>
          <li>Se puede cancelar hasta {{ d.regla.plazo_cancelacion_horas }} horas antes</li>
        </ul>
      }
      @for (s of d.semanas; track s.inicio) {
        <p class="mensaje info">Te quedan {{ max0(s.maximo - s.usadas) }} de {{ s.maximo }} reservas de este espacio en esa semana.</p>
      }
      @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
      @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }

      <div [class]="vista() === 'semana' ? 'semana' : 'dia'">
        @for (dia of d.dias; track dia.fecha) {
          <section>
            @if (vista() === 'semana') { <h2 class="cabecera-dia">{{ textoDia(dia.fecha) }}</h2> }
            <ul class="bloques">
              @for (b of dia.bloques; track b.inicio) {
                <li>
                  <button type="button" class="bloque" [class]="'bloque ' + b.estado" (click)="elegir(b)"
                          [attr.aria-disabled]="!accionable(b)" [attr.aria-label]="horario(b) + ', ' + textoEstado(b)">
                    <strong>{{ horario(b) }}</strong>
                    <span>{{ textoEstado(b) }}</span>
                  </button>
                </li>
              } @empty {
                <li class="ayuda">Sin bloques este día.</li>
              }
            </ul>
          </section>
        }
      </div>
      <p class="ayuda">Verde: libre, tócalo para reservar. Rojo: tu reserva. Gris: reservado por otro vecino (sin nombre).
        Rayado: bloqueado. Borde punteado: aún no se puede reservar.</p>
    } @else if (error()) {
      <p class="mensaje error" role="alert">{{ error() }}</p>
    } @else {
      <p class="ayuda">Cargando disponibilidad…</p>
    }
  `,
  styles: `
    .controles, .navegacion { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 16px; }
    .segmentos { display: inline-flex; gap: 4px; }
    .navegacion input { width: auto; flex: 1; min-width: 160px; max-width: 260px; }
    .titulo-fecha { font-size: 20px; font-weight: 700; }
    .reglas { padding-left: 32px; }
    .bloques { list-style: none; padding: 0; margin: 0 0 16px; display: grid; gap: 8px;
               grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); }
    .semana { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; }
    .semana .bloques { grid-template-columns: 1fr; }
    .semana .bloque { padding: 8px; font-size: 14px; }
    .cabecera-dia { font-size: 15px; margin: 0 0 8px; }
    .bloque { width: 100%; min-height: 64px; flex-direction: column; align-items: flex-start; text-align: left;
              border-radius: 8px; padding: 12px 16px; gap: 2px; color: var(--texto); background: var(--gris-claro);
              border: 2px solid var(--borde); cursor: default; }
    .bloque.libre { background: var(--verde-claro); border-color: var(--verde); cursor: pointer; }
    .bloque.propia { background: var(--rojo-claro); border-color: var(--rojo); }
    .bloque.reservado { background: var(--gris-claro); border-color: var(--borde); }
    .bloque.bloqueado { background: repeating-linear-gradient(45deg, #F2F2F2, #F2F2F2 8px, #DADADA 8px, #DADADA 16px); }
    .bloque.anticipacion_minima, .bloque.anticipacion_maxima { background: #fff; border-style: dashed; color: var(--ayuda); }
    .bloque.pasado { background: #fff; color: var(--ayuda); }
    @media (max-width: 900px) { .semana { grid-template-columns: 1fr; } }
  `,
})
export class Calendario implements OnInit {
  private api = inject(Api);
  private router = inject(Router);
  private dialogos = inject(Dialogos);
  protected sesion = inject(Sesion);
  readonly id = input.required<string>();
  readonly presencial = input<string>();
  readonly dia = input<string>();   // la fecha elegida se mantiene al volver desde «Confirmar reserva»
  protected hoyTexto = hoy();
  protected datos = signal<Disponibilidad | null>(null);
  protected vista = signal<'dia' | 'semana'>('dia');
  protected fecha = signal(sumarDias(hoy(), 1));
  protected verReglas = signal(false);
  protected error = signal('');
  protected mensaje = signal('');
  protected duracion = textoDuracion;
  protected horario = (b: Bloque) => textoHorario(b.inicio, b.fin);
  protected textoDia = textoDiaDeFecha;
  protected max0 = (n: number) => Math.max(0, n);
  protected tituloFecha = computed(() => {
    const d = this.datos();
    if (!d) return '';
    if (this.vista() === 'dia') return textoDiaDeFecha(this.fecha());
    return `Semana del ${textoDiaDeFecha(d.dias[0].fecha)} al ${textoDiaDeFecha(d.dias[d.dias.length - 1].fecha)}`;
  });

  ngOnInit(): Promise<void> {
    const dia = this.dia();
    if (dia && /^\d{4}-\d{2}-\d{2}$/.test(dia)) this.fecha.set(dia);
    return this.cargar();
  }

  protected async cargar(): Promise<void> {
    const desde = this.vista() === 'dia' ? this.fecha() : lunesDe(this.fecha());
    const hasta = this.vista() === 'dia' ? desde : sumarDias(desde, 6);
    try {
      this.datos.set(await this.api.get<Disponibilidad>(`/espacios/${this.id()}/disponibilidad`, { desde, hasta }));
      this.error.set('');
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected cambiarVista(v: 'dia' | 'semana'): void {
    this.vista.set(v);  // el espacio y la fecha elegidos se mantienen
    void this.cargar();
  }

  protected mover(pasos: number): void {
    this.fecha.set(sumarDias(this.fecha(), pasos * (this.vista() === 'dia' ? 1 : 7)));
    void this.cargar();
  }

  protected irA(fecha: string): void {
    if (fecha) { this.fecha.set(fecha); void this.cargar(); }
  }

  protected accionable(b: Bloque): boolean {
    return b.estado === 'libre' || (b.estado === 'reservado' && this.sesion.usuario()?.rol === 'residente' && !b.lista_espera);
  }

  protected textoEstado(b: Bloque): string {
    const r = this.datos()?.regla;
    switch (b.estado) {
      case 'libre': return 'Libre · Toca para reservar';
      case 'propia': return `Tu reserva · ${b.codigo}`;
      case 'reservado':
        if (b.departamento) return `Reservado · Depto. ${b.departamento}`;
        if (b.lista_espera === 'notificada') return 'Reservado · Se liberó para ti: confírmalo en Mis reservas';
        if (b.lista_espera) return 'Reservado · Estás en la lista de espera';
        return this.sesion.usuario()?.rol === 'residente' ? 'Reservado · Toca para anotarte en la lista de espera' : 'Reservado';
      case 'bloqueado': return `Bloqueado · ${b.motivo}`;
      case 'anticipacion_minima': return `No disponible: se reserva con ${r?.anticipacion_min_horas} h de anticipación`;
      case 'anticipacion_maxima': return `No disponible: se reserva con hasta ${r?.anticipacion_max_dias} días de anticipación`;
      default: return 'Horario pasado';
    }
  }

  protected async elegir(b: Bloque): Promise<void> {
    if (!this.accionable(b)) return;
    if (b.estado === 'libre') {
      await this.router.navigate(['/reservar'], {
        queryParams: { espacio: this.id(), inicio: b.inicio, ...(this.presencial() ? { presencial: 1 } : {}) },
      });
      return;
    }
    const ok = await this.dialogos.confirmar('Lista de espera',
      `El bloque ${this.horario(b)} está reservado. ¿Quieres anotarte en la lista de espera? Si se libera, te avisaremos ` +
      'por correo y tendrás 2 horas para confirmarlo.', 'Anotarme');
    if (!ok) return;
    try {
      const r = await this.api.post<{ posicion: number }>('/lista-espera', { espacio_id: this.id(), inicio: b.inicio });
      this.mensaje.set(`Quedaste en la lista de espera en el lugar ${r.posicion}.`);
      this.error.set('');
      await this.cargar();
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
