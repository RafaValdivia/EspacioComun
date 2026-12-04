import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Espacio } from '../nucleo/modelos';
import { Api, errorApi } from '../nucleo/servicios';

const TIPOS = { cancha: 'Cancha', quincho: 'Quincho', sala: 'Sala', piscina: 'Piscina', azotea: 'Azotea' };

/** RF09 · Configurar los espacios del catálogo (nombre, tipo, capacidad, descripción, foto y estado). */
@Component({
  selector: 'app-admin-espacios',
  imports: [FormsModule],
  template: `
    <h1>Espacios</h1>
    @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    <table class="adaptable">
      <thead><tr><th>Nombre</th><th>Tipo</th><th>Capacidad</th><th>Estado</th><th>Acción</th></tr></thead>
      <tbody>
        @for (e of espacios(); track e.id) {
          <tr>
            <td data-etiqueta="Nombre">{{ e.nombre }}</td>
            <td data-etiqueta="Tipo">{{ tipos[e.tipo] }}</td>
            <td data-etiqueta="Capacidad">{{ e.capacidad }} personas</td>
            <td data-etiqueta="Estado"><span class="estado" [class]="e.activo ? 'estado confirmada' : 'estado cancelada'">{{ e.activo ? 'Activo' : 'Inactivo' }}</span></td>
            <td data-etiqueta="Acción" class="acciones-celda"><button type="button" class="texto" (click)="editar(e)">Editar</button></td>
          </tr>
        }
      </tbody>
    </table>
    <button type="button" class="secundario" (click)="nuevo()">+ Nuevo espacio</button>

    @if (form(); as f) {
      <form class="tarjeta formulario" (ngSubmit)="guardar()">
        <h2>{{ f.id ? 'Editar espacio' : 'Nuevo espacio' }}</h2>
        <div class="rejilla">
          <div class="campo"><label for="nombre">Nombre</label><input id="nombre" name="nombre" [(ngModel)]="f.nombre" maxlength="60" required></div>
          <div class="campo"><label for="tipo">Tipo</label>
            <select id="tipo" name="tipo" [(ngModel)]="f.tipo">@for (t of tiposLista; track t[0]) { <option [value]="t[0]">{{ t[1] }}</option> }</select></div>
          <div class="campo"><label for="cap">Capacidad (1 a 200 personas)</label><input id="cap" name="cap" type="number" min="1" max="200" [(ngModel)]="f.capacidad" required></div>
        </div>
        <div class="campo"><label for="desc">Descripción</label><textarea id="desc" name="desc" [(ngModel)]="f.descripcion" maxlength="500"></textarea></div>
        <div class="campo"><label for="foto">Foto del catálogo (dirección https://, opcional)</label><input id="foto" name="foto" type="url" [(ngModel)]="f.foto_url"></div>
        <label class="casilla campo"><input type="checkbox" name="activo" [(ngModel)]="f.activo"> Visible para reservar</label>
        @if (!f.id) {
          <p class="ayuda">Reglas iniciales (luego se ajustan en «Reglas de uso»): 10:00 a 22:00, bloques de 180 minutos,
            anticipación de 24 horas a 14 días, 2 reservas por semana y cancelación hasta 24 horas antes.</p>
        }
        <div class="acciones">
          <button type="submit">Guardar</button>
          <button type="button" class="secundario" (click)="form.set(null)">Cancelar</button>
        </div>
      </form>
    }
  `,
  styles: `.formulario { margin-top: 16px; }`,
})
export class AdminEspacios implements OnInit {
  private api = inject(Api);
  protected tipos = TIPOS;
  protected tiposLista = Object.entries(TIPOS);
  protected espacios = signal<Espacio[]>([]);
  protected form = signal<(Partial<Espacio> & { id?: string }) | null>(null);
  protected mensaje = signal('');
  protected error = signal('');

  async ngOnInit(): Promise<void> {
    this.espacios.set(await this.api.get<Espacio[]>('/espacios'));
  }

  protected editar(e: Espacio): void {
    this.form.set({ id: e.id, nombre: e.nombre, tipo: e.tipo, capacidad: e.capacidad, descripcion: e.descripcion ?? '',
      foto_url: e.foto_url ?? '', activo: e.activo });
  }

  protected nuevo(): void {
    this.form.set({ nombre: '', tipo: 'quincho', capacidad: 10, descripcion: '', foto_url: '', activo: true });
  }

  protected async guardar(): Promise<void> {
    const f = this.form();
    if (!f) return;
    const espacio = { nombre: f.nombre, tipo: f.tipo, capacidad: Number(f.capacidad), descripcion: f.descripcion || null,
      foto_url: f.foto_url || null, activo: f.activo };
    this.mensaje.set('');
    this.error.set('');
    try {
      if (f.id) {
        await this.api.put(`/espacios/${f.id}`, espacio);
      } else {
        await this.api.post('/espacios', { espacio, regla: { hora_inicio: '10:00', hora_fin: '22:00', duracion_bloque_min: 180,
          anticipacion_min_horas: 24, anticipacion_max_dias: 14, max_reservas_semana: 2, plazo_cancelacion_horas: 24 } });
      }
      this.mensaje.set('Espacio guardado. El cambio quedó en la auditoría.');
      this.form.set(null);
      this.espacios.set(await this.api.get<Espacio[]>('/espacios'));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
