import { Component, inject, input, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Espacio } from '../nucleo/modelos';
import { Api, errorApi } from '../nucleo/servicios';

export function textoDuracion(min?: number): string {
  if (!min) return '';
  return min % 60 === 0 ? `${min / 60} h` : `${min} min`;
}

/** RF03 · Catálogo de espacios con fotos, capacidad, horarios y reglas (primer nivel de la información). */
@Component({
  selector: 'app-catalogo',
  imports: [RouterLink],
  template: `
    <h1>{{ presencial() ? 'Reserva presencial · elige el espacio' : 'Espacios comunes' }}</h1>
    @if (presencial()) {
      <p class="mensaje info">Reserva a nombre del departamento de un residente que lo pide en persona.
        Se aplican las mismas reglas que en la reserva del residente.</p>
    }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    <div class="lista">
      @for (e of espacios(); track e.id) {
        <article class="tarjeta">
          @if (e.foto_url) {
            <img class="foto" [src]="e.foto_url" [alt]="'Foto de ' + e.nombre">
          } @else {
            <div class="foto inicial" aria-hidden="true">{{ e.nombre.charAt(0) }}</div>
          }
          <h2>{{ e.nombre }}</h2>
          <p class="ayuda">Capacidad: {{ e.capacidad }} personas · {{ e.hora_inicio?.slice(0, 5) }} a {{ e.hora_fin?.slice(0, 5) }}</p>
          @if (e.descripcion) { <p>{{ e.descripcion }}</p> }
          @if (e.duracion_bloque_min) {
            <p class="ayuda">Bloques de {{ duracion(e.duracion_bloque_min) }} · máximo {{ e.max_reservas_semana }} por semana ·
              cancelar hasta {{ e.plazo_cancelacion_horas }} h antes</p>
            <a class="boton" [routerLink]="['/espacios', e.id]" [queryParams]="presencial() ? { presencial: 1 } : {}">
              Ver disponibilidad</a>
          } @else {
            <p class="ayuda">Este espacio aún no tiene reglas de uso.</p>
          }
        </article>
      } @empty {
        <p class="ayuda">No hay espacios disponibles.</p>
      }
    </div>
  `,
  styles: `
    .lista { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
    h2 { margin: 8px 0; font-size: 20px; }
    .foto { width: 100%; height: 140px; object-fit: cover; border-radius: 8px; }
    .inicial { background: #F6D7DD; color: var(--rojo); font-size: 40px; font-weight: 700; display: flex;
               align-items: center; justify-content: center; }
  `,
})
export class Catalogo implements OnInit {
  private api = inject(Api);
  readonly presencial = input<boolean>(false);
  protected espacios = signal<Espacio[]>([]);
  protected error = signal('');
  protected duracion = textoDuracion;

  async ngOnInit(): Promise<void> {
    try {
      this.espacios.set(await this.api.get<Espacio[]>('/espacios'));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
