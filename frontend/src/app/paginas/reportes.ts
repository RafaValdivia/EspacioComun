import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { hoy, sumarDias, textoDiaDeFecha } from '../nucleo/fechas';
import { Api, errorApi, Sesion } from '../nucleo/servicios';

interface Totales { reservas: number; cancelaciones: number; inasistencias: number; usadas: number; tasa_inasistencia: number; }
interface Reporte {
  desde: string; hasta: string;
  totales: Totales;
  anterior: Totales & { desde: string; hasta: string };
  demanda: { franja: string; reservas: number }[];
  por_espacio: { id: string; espacio: string; reservas: number; cancelaciones: number; inasistencias: number }[];
}

/** HU08 · Reportes de uso, cancelaciones e inasistencias por espacio y período (datos agregados). */
@Component({
  selector: 'app-reportes',
  imports: [FormsModule],
  template: `
    <h1>Reportes de uso</h1>
    <p class="mensaje info">{{ esComite() ? 'Vista de solo lectura para el comité. ' : '' }}Los datos son agregados y no muestran información personal.</p>
    <div class="filtros">
      <div class="campo">
        <label for="periodo">Período</label>
        <select id="periodo" [(ngModel)]="periodo" (ngModelChange)="cambiarPeriodo()">
          <option value="7">Últimos 7 días</option>
          <option value="30">Últimos 30 días</option>
          <option value="90">Últimos 3 meses</option>
          <option value="365">Últimos 12 meses</option>
          <option value="otro">Elegir fechas</option>
        </select>
      </div>
      @if (periodo === 'otro') {
        <div class="campo"><label for="desde">Desde</label><input id="desde" type="date" [(ngModel)]="desde" (change)="cargar()"></div>
        <div class="campo"><label for="hasta">Hasta</label><input id="hasta" type="date" [(ngModel)]="hasta" (change)="cargar()"></div>
      }
      <div class="campo">
        <label for="espacio">Espacio</label>
        <select id="espacio" [(ngModel)]="espacio" (ngModelChange)="cargar()">
          <option value="">Todos los espacios</option>
          @for (e of espacios(); track e.id) { <option [value]="e.id">{{ e.espacio }}</option> }
        </select>
      </div>
      <div class="campo exportar"><button type="button" class="secundario" (click)="exportar()">Exportar CSV</button></div>
    </div>
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }

    @if (datos(); as d) {
      <p class="ayuda">Del {{ dia(d.desde) }} al {{ dia(d.hasta) }}. Se compara con el período anterior del mismo largo
        ({{ dia(d.anterior.desde) }} al {{ dia(d.anterior.hasta) }}).</p>
      <div class="indicadores">
        @for (k of indicadores(); track k.nombre) {
          <div class="tarjeta indicador">
            <span class="valor">{{ k.valor }}{{ k.sufijo }}</span>
            <span>{{ k.nombre }}</span>
            <small class="ayuda">Período anterior: {{ k.anterior }}{{ k.sufijo }} ({{ k.diferencia }})</small>
          </div>
        }
      </div>

      <h2>Horarios de mayor demanda</h2>
      <ul class="barras" aria-label="Reservas por horario">
        @for (f of d.demanda; track f.franja) {
          <li [title]="f.franja + ': ' + f.reservas + ' reservas'">
            <span class="franja">{{ f.franja }}</span>
            <span class="pista"><span class="barra" [style.width.%]="ancho(f.reservas)"></span></span>
            <span class="numero">{{ f.reservas }}</span>
          </li>
        } @empty {
          <li class="ayuda">Sin reservas en el período.</li>
        }
      </ul>

      <h2>Detalle por espacio</h2>
      <table class="adaptable">
        <thead><tr><th>Espacio</th><th>Reservas</th><th>Cancelaciones</th><th>Inasistencias</th></tr></thead>
        <tbody>
          @for (e of d.por_espacio; track e.id) {
            <tr>
              <td data-etiqueta="Espacio">{{ e.espacio }}</td>
              <td data-etiqueta="Reservas">{{ e.reservas }}</td>
              <td data-etiqueta="Cancelaciones">{{ e.cancelaciones }}</td>
              <td data-etiqueta="Inasistencias">{{ e.inasistencias }}</td>
            </tr>
          }
        </tbody>
      </table>
    }
  `,
  styles: `
    .filtros { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-end; }
    .filtros .campo { min-width: 180px; } .exportar { min-width: 0 !important; }
    .indicadores { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px; }
    .indicador { display: flex; flex-direction: column; gap: 4px; }
    .valor { font-size: 32px; font-weight: 700; color: var(--titulo); }
    .barras { list-style: none; padding: 0; margin: 0 0 24px; display: grid; gap: 8px; }
    .barras li { display: grid; grid-template-columns: 110px 1fr 48px; gap: 12px; align-items: center; }
    .pista { height: 20px; }
    .barra { display: block; height: 100%; min-width: 2px; background: var(--rojo); border-radius: 0 4px 4px 0; }
    .numero { text-align: right; color: var(--texto); }
  `,
})
export class Reportes implements OnInit {
  private api = inject(Api);
  private sesion = inject(Sesion);
  protected periodo = '30';
  protected desde = sumarDias(hoy(), -29);
  protected hasta = hoy();
  protected espacio = '';
  protected datos = signal<Reporte | null>(null);
  protected espacios = signal<{ id: string; espacio: string }[]>([]);
  protected error = signal('');
  protected dia = textoDiaDeFecha;
  protected esComite = computed(() => this.sesion.usuario()?.rol === 'comite');
  private maximo = computed(() => Math.max(1, ...(this.datos()?.demanda.map((d) => d.reservas) ?? [1])));
  protected indicadores = computed(() => {
    const d = this.datos();
    if (!d) return [];
    const fila = (nombre: string, valor: number, anterior: number, sufijo = '') => ({
      nombre, valor, anterior, sufijo,
      diferencia: valor === anterior ? 'sin cambio' : `${valor > anterior ? '+' : ''}${valor - anterior}${sufijo}`,
    });
    return [
      fila('Reservas', d.totales.reservas, d.anterior.reservas),
      fila('Cancelaciones', d.totales.cancelaciones, d.anterior.cancelaciones),
      fila('Inasistencias', d.totales.inasistencias, d.anterior.inasistencias),
      fila('Tasa de inasistencia', d.totales.tasa_inasistencia, d.anterior.tasa_inasistencia, ' %'),
    ];
  });

  ngOnInit(): Promise<void> {
    return this.cargar();
  }

  protected ancho(n: number): number {
    return (n / this.maximo()) * 100;
  }

  protected cambiarPeriodo(): void {
    if (this.periodo !== 'otro') {
      this.hasta = hoy();
      this.desde = sumarDias(this.hasta, -(Number(this.periodo) - 1));
      void this.cargar();
    }
  }

  private parametros(): Record<string, string> {
    return { desde: this.desde, hasta: this.hasta, ...(this.espacio ? { espacio_id: this.espacio } : {}) };
  }

  protected async cargar(): Promise<void> {
    try {
      const d = await this.api.get<Reporte>('/reportes', this.parametros());
      this.datos.set(d);
      if (!this.espacio) this.espacios.set(d.por_espacio.map((e) => ({ id: e.id, espacio: e.espacio })));
      this.error.set('');
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async exportar(): Promise<void> {
    try {
      const archivo = await this.api.archivo('/reportes/csv', this.parametros());
      const url = URL.createObjectURL(archivo);
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = `reporte_${this.desde}_${this.hasta}.csv`;
      enlace.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
