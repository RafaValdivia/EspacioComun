import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { TablaAuditoria } from '../componentes/tabla-auditoria';
import { hoy, isoChile, sumarDias, textoFechaHora } from '../nucleo/fechas';
import { Espacio, Regla } from '../nucleo/modelos';
import { Api, Dialogos, errorApi } from '../nucleo/servicios';

interface BloqueoProgramado { id: string; espacio_id: string; espacio: string; inicio: string; fin: string; motivo: string; }

const HORAS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`);

/** HU03 · Configurar reglas de uso (RF09) y bloquear el espacio (RF10), con registro de auditoría. */
@Component({
  selector: 'app-admin-reglas',
  imports: [FormsModule, TablaAuditoria],
  template: `
    <h1>Reglas de uso{{ espacio() ? ' · ' + espacio()!.nombre : '' }}</h1>
    <p class="ayuda">Rol: administrador · Los valores se toman del reglamento de copropiedad aprobado.</p>
    @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }

    <form class="tarjeta" (ngSubmit)="guardar()">
      <div class="campo">
        <label for="espacio">Espacio</label>
        <select id="espacio" name="espacio" [ngModel]="espacioId()" (ngModelChange)="elegir($event)">
          @for (e of espacios(); track e.id) { <option [value]="e.id">{{ e.nombre }}{{ e.activo ? '' : ' (inactivo)' }}</option> }
        </select>
      </div>
      <div class="rejilla">
        <div class="campo"><label for="hi">Hora de inicio</label>
          <select id="hi" name="hi" [(ngModel)]="regla.hora_inicio">@for (h of horas; track h) { <option [value]="h">{{ h }}</option> }</select></div>
        <div class="campo"><label for="hf">Hora de término</label>
          <select id="hf" name="hf" [(ngModel)]="regla.hora_fin">@for (h of horas; track h) { <option [value]="h">{{ h }}</option> }</select></div>
        <div class="campo"><label for="dur">Duración del bloque (minutos)</label>
          <input id="dur" name="dur" type="number" min="30" max="480" step="30" [(ngModel)]="regla.duracion_bloque_min" required></div>
        <div class="campo"><label for="amin">Anticipación mínima (horas)</label>
          <input id="amin" name="amin" type="number" min="0" max="168" [(ngModel)]="regla.anticipacion_min_horas" required></div>
        <div class="campo"><label for="amax">Anticipación máxima (días)</label>
          <input id="amax" name="amax" type="number" min="1" max="90" [(ngModel)]="regla.anticipacion_max_dias" required></div>
        <div class="campo"><label for="max">Reservas por departamento a la semana</label>
          <input id="max" name="max" type="number" min="1" max="14" [(ngModel)]="regla.max_reservas_semana" required></div>
        <div class="campo"><label for="plazo">Plazo de cancelación (horas antes)</label>
          <input id="plazo" name="plazo" type="number" min="0" max="72" [(ngModel)]="regla.plazo_cancelacion_horas" required></div>
      </div>
      <p class="mensaje aviso">Los cambios se aplican solo a las reservas nuevas; las ya confirmadas se mantienen.
        Cada cambio queda en la auditoría.</p>
      <div class="acciones">
        <button type="submit">Guardar reglas</button>
        <button type="button" class="secundario" (click)="elegir(espacioId())">Cancelar</button>
      </div>
    </form>

    <h2>Bloqueos programados</h2>
    <ul class="lista-bloqueos">
      @for (b of bloqueosEspacio(); track b.id) {
        <li class="tarjeta fila">
          <div><strong>{{ fecha(b.inicio) }} – {{ fecha(b.fin) }}</strong><br>{{ b.motivo }}</div>
          <button type="button" class="texto" (click)="eliminarBloqueo(b)">Eliminar</button>
        </li>
      } @empty {
        <li class="ayuda">No hay bloqueos programados para este espacio.</li>
      }
    </ul>

    <form class="tarjeta" (ngSubmit)="bloquear()">
      <h3>+ Nuevo bloqueo</h3>
      <div class="rejilla">
        <div class="campo"><label for="bd">Desde (fecha)</label><input id="bd" name="bd" type="date" [(ngModel)]="bloqueo.desde" required></div>
        <div class="campo"><label for="bdh">Desde (hora)</label><input id="bdh" name="bdh" type="time" [(ngModel)]="bloqueo.desdeHora" required></div>
        <div class="campo"><label for="bh">Hasta (fecha)</label><input id="bh" name="bh" type="date" [(ngModel)]="bloqueo.hasta" required></div>
        <div class="campo"><label for="bhh">Hasta (hora)</label><input id="bhh" name="bhh" type="time" [(ngModel)]="bloqueo.hastaHora" required></div>
      </div>
      <div class="campo"><label for="motivo">Motivo (obligatorio)</label>
        <input id="motivo" name="motivo" [(ngModel)]="bloqueo.motivo" maxlength="200" placeholder="Ej.: mantención de la parrilla" required></div>
      <button type="submit">Bloquear</button>
      <p class="ayuda">Si el bloqueo afecta reservas confirmadas, se cancelan y se avisa por correo a los departamentos afectados.</p>
    </form>

    <h2>Registro de cambios (auditoría)</h2>
    <app-tabla-auditoria [entidades]="['regla_espacio', 'bloqueo', 'espacio']" [version]="version()" />
  `,
  styles: `
    .lista-bloqueos { list-style: none; padding: 0; }
    .fila { display: flex; justify-content: space-between; align-items: center; gap: 8px; background: var(--gris-claro); border: 0; }
  `,
})
export class AdminReglas implements OnInit {
  private api = inject(Api);
  private dialogos = inject(Dialogos);
  protected horas = HORAS;
  protected espacios = signal<Espacio[]>([]);
  protected espacioId = signal('');
  protected espacio = computed(() => this.espacios().find((e) => e.id === this.espacioId()));
  protected bloqueos = signal<BloqueoProgramado[]>([]);
  protected bloqueosEspacio = computed(() => this.bloqueos().filter((b) => b.espacio_id === this.espacioId()));
  protected regla: Regla = { hora_inicio: '10:00', hora_fin: '22:00', duracion_bloque_min: 180, anticipacion_min_horas: 24,
    anticipacion_max_dias: 14, max_reservas_semana: 2, plazo_cancelacion_horas: 24 };
  protected bloqueo = { desde: sumarDias(hoy(), 1), desdeHora: '00:00', hasta: sumarDias(hoy(), 2), hastaHora: '00:00', motivo: '' };
  protected mensaje = signal('');
  protected error = signal('');
  protected version = signal(0);
  protected fecha = textoFechaHora;

  async ngOnInit(): Promise<void> {
    this.espacios.set(await this.api.get<Espacio[]>('/espacios'));
    if (this.espacios().length) this.elegir(this.espacios()[0].id);
    await this.cargarBloqueos();
  }

  protected elegir(id: string): void {
    this.espacioId.set(id);
    const e = this.espacios().find((x) => x.id === id);
    if (e?.hora_inicio) {
      this.regla = { hora_inicio: e.hora_inicio.slice(0, 5), hora_fin: e.hora_fin!.slice(0, 5),
        duracion_bloque_min: e.duracion_bloque_min!, anticipacion_min_horas: e.anticipacion_min_horas!,
        anticipacion_max_dias: e.anticipacion_max_dias!, max_reservas_semana: e.max_reservas_semana!,
        plazo_cancelacion_horas: e.plazo_cancelacion_horas! };
    }
  }

  private async cargarBloqueos(): Promise<void> {
    this.bloqueos.set(await this.api.get<BloqueoProgramado[]>('/bloqueos'));
  }

  private async hacer(accion: () => Promise<string>): Promise<void> {
    this.mensaje.set('');
    this.error.set('');
    try {
      this.mensaje.set(await accion());
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
    this.version.update((v) => v + 1);
  }

  protected guardar(): Promise<void> {
    if (this.regla.hora_fin <= this.regla.hora_inicio) {
      this.mensaje.set('');
      this.error.set('La hora de término debe ser posterior a la hora de inicio.');
      return Promise.resolve();
    }
    return this.hacer(async () => {
      const r = await this.api.put<{ mensaje: string }>(`/espacios/${this.espacioId()}/reglas`, this.regla);
      this.espacios.set(await this.api.get<Espacio[]>('/espacios'));
      return r.mensaje;
    });
  }

  protected bloquear(): Promise<void> {
    return this.hacer(async () => {
      const r = await this.api.post<{ reservas_canceladas: string[] }>('/bloqueos', {
        espacio_id: this.espacioId(), motivo: this.bloqueo.motivo,
        inicio: isoChile(this.bloqueo.desde, this.bloqueo.desdeHora), fin: isoChile(this.bloqueo.hasta, this.bloqueo.hastaHora),
      });
      await this.cargarBloqueos();
      this.bloqueo.motivo = '';
      return r.reservas_canceladas.length
        ? `Espacio bloqueado. Se cancelaron y avisaron las reservas ${r.reservas_canceladas.join(', ')}.`
        : 'Espacio bloqueado. No había reservas afectadas.';
    });
  }

  protected async eliminarBloqueo(b: BloqueoProgramado): Promise<void> {
    const ok = await this.dialogos.confirmar('Eliminar bloqueo', `¿Eliminar el bloqueo «${b.motivo}»? El espacio volverá a estar disponible.`, 'Eliminar');
    if (ok) await this.hacer(async () => {
      await this.api.delete(`/bloqueos/${b.id}`);
      await this.cargarBloqueos();
      return 'Bloqueo eliminado.';
    });
  }
}
