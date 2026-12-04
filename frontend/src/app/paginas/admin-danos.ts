import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { hoy, sumarDias, textoFechaHora } from '../nucleo/fechas';
import { Api, errorApi } from '../nucleo/servicios';

interface Dano {
  reserva_id: string; codigo: string; espacio: string; departamento: string; inicio: string;
  devolucion_en: string; dano_detalle: string; foto_clave: string | null;
}

/** BPMN de uso del espacio: el administrador revisa el daño (con foto, solo lectura) y define la acción. */
@Component({
  selector: 'app-admin-danos',
  imports: [FormsModule],
  template: `
    <h1>Daños registrados</h1>
    <div class="rejilla filtros">
      <div class="campo"><label for="desde">Desde</label><input id="desde" type="date" [(ngModel)]="desde" (change)="cargar()"></div>
      <div class="campo"><label for="hasta">Hasta</label><input id="hasta" type="date" [(ngModel)]="hasta" (change)="cargar()"></div>
    </div>
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    @for (d of danos(); track d.reserva_id) {
      <article class="tarjeta">
        <h2>{{ d.espacio }} · Reserva {{ d.codigo }}</h2>
        <p class="ayuda">Departamento {{ d.departamento }} · devuelto el {{ fecha(d.devolucion_en) }}</p>
        <p>{{ d.dano_detalle }}</p>
        @if (fotos()[d.reserva_id]; as url) {
          <img class="foto" [src]="url" [alt]="'Foto del daño de la reserva ' + d.codigo">
        } @else if (d.foto_clave) {
          <button type="button" class="secundario" (click)="verFoto(d)">Ver foto</button>
        } @else {
          <p class="ayuda">Sin foto.</p>
        }
      </article>
    } @empty {
      <p class="ayuda">No hay daños registrados en el período.</p>
    }
  `,
  styles: `.filtros { max-width: 560px; } .foto { max-width: 100%; border-radius: 8px; } h2 { font-size: 18px; }`,
})
export class AdminDanos implements OnInit {
  private api = inject(Api);
  protected desde = sumarDias(hoy(), -30);
  protected hasta = hoy();
  protected danos = signal<Dano[]>([]);
  protected fotos = signal<Record<string, string>>({});
  protected error = signal('');
  protected fecha = textoFechaHora;

  ngOnInit(): Promise<void> {
    return this.cargar();
  }

  protected async cargar(): Promise<void> {
    try {
      this.danos.set(await this.api.get<Dano[]>('/danos', { desde: this.desde, hasta: this.hasta }));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async verFoto(d: Dano): Promise<void> {
    try {
      const r = await this.api.get<{ url: string }>(`/reservas/${d.reserva_id}/fotos/${d.foto_clave}`);
      this.fotos.update((f) => ({ ...f, [d.reserva_id]: r.url }));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
