import { Component, inject, OnInit, signal } from '@angular/core';
import { TablaAuditoria } from '../componentes/tabla-auditoria';
import { textoFechaHora } from '../nucleo/fechas';
import { Api, Dialogos, errorApi } from '../nucleo/servicios';

interface Solicitud {
  id: string; nombre: string; correo: string; telefono: string | null; tipo_residente: string;
  consentimiento_en: string; eliminacion_solicitada_en: string | null; torre: string | null; numero: string;
}

/** RF01 · Validar residentes con el listado de la administración; desactivar cuentas que dejan el condominio. */
@Component({
  selector: 'app-admin-validar',
  imports: [TablaAuditoria],
  template: `
    <h1>Validar residentes</h1>
    @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    <table class="adaptable">
      <thead><tr><th>Solicitante</th><th>Departamento</th><th>Listado de la administración</th><th>Acción</th></tr></thead>
      <tbody>
        @for (s of pendientes(); track s.id) {
          <tr>
            <td data-etiqueta="Solicitante">{{ s.nombre }}<br><small>{{ s.correo }} · {{ fecha(s.consentimiento_en) }} · {{ s.tipo_residente }}</small></td>
            <td data-etiqueta="Departamento">{{ s.torre ? 'Torre ' + s.torre + ' · ' : '' }}{{ s.numero }}</td>
            <td data-etiqueta="Listado de la administración">
              <span class="estado coincide">Coincide</span>
            </td>
            <td data-etiqueta="Acción" class="acciones-celda">
              <div class="botones">
                <button type="button" (click)="validar(s, true)">Aprobar</button>
                <button type="button" class="secundario" (click)="validar(s, false)">Rechazar</button>
              </div>
            </td>
          </tr>
        } @empty {
          <tr><td colspan="4">No hay solicitudes pendientes.</td></tr>
        }
      </tbody>
    </table>
    <p class="ayuda">Una cuenta solo se activa cuando su departamento coincide con el listado que entrega la administración.</p>

    <h2>Residentes activos</h2>
    <table class="adaptable">
      <thead><tr><th>Residente</th><th>Departamento</th><th>Acción</th></tr></thead>
      <tbody>
        @for (s of activos(); track s.id) {
          <tr>
            <td data-etiqueta="Residente">{{ s.nombre }}<br><small>{{ s.correo }}</small>
              @if (s.eliminacion_solicitada_en) { <br><span class="estado pendiente">Pidió eliminar sus datos</span> }</td>
            <td data-etiqueta="Departamento">{{ s.torre ? 'Torre ' + s.torre + ' · ' : '' }}{{ s.numero }}</td>
            <td data-etiqueta="Acción" class="acciones-celda">
              <button type="button" class="secundario" (click)="desactivar(s)">Desactivar cuenta</button>
            </td>
          </tr>
        } @empty {
          <tr><td colspan="3">No hay residentes activos.</td></tr>
        }
      </tbody>
    </table>

    <h2>Registro de cambios (auditoría)</h2>
    <app-tabla-auditoria [entidades]="['usuario']" [version]="version()" />
  `,
  styles: `.botones { display: flex; gap: 8px; flex-wrap: wrap; }`,
})
export class AdminValidar implements OnInit {
  private api = inject(Api);
  private dialogos = inject(Dialogos);
  protected pendientes = signal<Solicitud[]>([]);
  protected activos = signal<Solicitud[]>([]);
  protected mensaje = signal('');
  protected error = signal('');
  protected version = signal(0);
  protected fecha = textoFechaHora;

  ngOnInit(): Promise<void> {
    return this.cargar();
  }

  private async cargar(): Promise<void> {
    const [p, a] = await Promise.all([this.api.get<Solicitud[]>('/usuarios', { estado: 'pendiente' }),
      this.api.get<Solicitud[]>('/usuarios', { estado: 'activo' })]);
    this.pendientes.set(p);
    this.activos.set(a);
    this.version.update((v) => v + 1);
  }

  protected async validar(s: Solicitud, aprobar: boolean): Promise<void> {
    if (!aprobar) {
      const ok = await this.dialogos.confirmar('Rechazar solicitud',
        `¿Rechazar la solicitud de ${s.nombre}? Sus datos se eliminarán y deberá volver a solicitar la cuenta.`, 'Rechazar');
      if (!ok) return;
    }
    await this.hacer(async () => (await this.api.patch<{ mensaje: string }>(`/usuarios/${s.id}/validar`, { aprobar })).mensaje);
  }

  protected async desactivar(s: Solicitud): Promise<void> {
    const ok = await this.dialogos.confirmar('Desactivar cuenta',
      `¿Desactivar la cuenta de ${s.nombre}? Sus reservas futuras se cancelarán y su historial quedará anonimizado.`,
      'Desactivar');
    if (ok) await this.hacer(async () => (await this.api.patch<{ mensaje: string }>(`/usuarios/${s.id}/desactivar`)).mensaje);
  }

  private async hacer(accion: () => Promise<string>): Promise<void> {
    this.mensaje.set('');
    this.error.set('');
    try {
      this.mensaje.set(await accion());
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
    await this.cargar();
  }
}
