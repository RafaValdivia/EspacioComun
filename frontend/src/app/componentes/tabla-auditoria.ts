import { Component, effect, inject, input, signal } from '@angular/core';
import { textoFechaHora } from '../nucleo/fechas';
import { Api, errorApi } from '../nucleo/servicios';

interface FilaAuditoria {
  id: number; fecha_hora: string; usuario: string; accion: string; entidad: string; detalle: unknown;
}

/** Registro de cambios (auditoría) con usuario, fecha, acción y el valor anterior y nuevo en JSON. */
@Component({
  selector: 'app-tabla-auditoria',
  template: `
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    <table class="adaptable">
      <thead><tr><th>Fecha y hora</th><th>Usuario</th><th>Acción</th><th>Entidad</th><th>Detalle</th></tr></thead>
      <tbody>
        @for (f of filas(); track f.id) {
          <tr>
            <td data-etiqueta="Fecha y hora">{{ fecha(f.fecha_hora) }}</td>
            <td data-etiqueta="Usuario">{{ f.usuario }}</td>
            <td data-etiqueta="Acción">{{ f.accion }}</td>
            <td data-etiqueta="Entidad">{{ f.entidad }}</td>
            <td data-etiqueta="Detalle"><code>{{ json(f.detalle) }}</code></td>
          </tr>
        } @empty {
          <tr><td colspan="5">Sin cambios registrados.</td></tr>
        }
      </tbody>
    </table>
  `,
  styles: `code { font-family: Consolas, monospace; font-size: 14px; word-break: break-word; }`,
})
export class TablaAuditoria {
  private api = inject(Api);
  readonly entidades = input<string[]>([]);
  readonly limite = input(20);
  readonly version = input(0);
  protected filas = signal<FilaAuditoria[]>([]);
  protected error = signal('');
  protected fecha = textoFechaHora;
  protected json = (d: unknown) => (d === null || d === undefined ? '' : JSON.stringify(d));

  constructor() {
    effect(() => {
      this.version();
      void this.cargar(this.entidades(), this.limite());
    });
  }

  private async cargar(entidades: string[], limite: number): Promise<void> {
    try {
      const listas = entidades.length
        ? await Promise.all(entidades.map((e) => this.api.get<FilaAuditoria[]>('/auditoria', { entidad: e, limite })))
        : [await this.api.get<FilaAuditoria[]>('/auditoria', { limite })];
      this.filas.set(listas.flat().sort((a, b) => b.fecha_hora.localeCompare(a.fecha_hora) || b.id - a.id).slice(0, limite));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
