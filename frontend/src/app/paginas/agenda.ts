import { HttpClient } from '@angular/common/http';
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { hoy, textoDiaDeFecha, textoFechaHora, textoHora, textoHorario } from '../nucleo/fechas';
import { Api, errorApi, Sesion } from '../nucleo/servicios';

interface FilaAgenda {
  id: string; codigo: string; espacio: string; departamento: string; inicio: string; fin: string;
  estado: string; creada_por: string; situacion: 'pendiente' | 'entregado' | 'devuelto' | 'inasistencia';
}
interface Registro {
  reserva: { codigo: string; espacio: string; departamento: string; inicio: string; fin: string };
  registro: { entrega_en: string | null; devolucion_en: string | null; dano: boolean; dano_detalle: string | null;
              foto_clave: string | null; conserje: string } | null;
}

const SITUACION = { pendiente: 'Pendiente', entregado: 'Entregado', devuelto: 'Devuelto', inasistencia: 'Inasistencia' };
const MAX_FOTO = 2 * 1024 * 1024;

/** HU06 · Agenda de conserjería: entrega, devolución y daños con foto opcional. */
@Component({
  selector: 'app-agenda',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="encabezado">
      <div>
        <h1>Agenda de conserjería · <span class="capital">{{ titulo() }}</span></h1>
        <p class="ayuda">Conserje: {{ sesion.usuario()?.nombre }}</p>
      </div>
      <a class="boton secundario" routerLink="/reserva-presencial">+ Reserva presencial</a>
    </div>
    <div class="campo fecha">
      <label for="fecha">Fecha</label>
      <input id="fecha" type="date" [ngModel]="fecha()" (ngModelChange)="cambiarFecha($event)">
    </div>
    <p class="mensaje info">Orden de registro: 1) Entrega. 2) Devolución o Registrar daño. Los botones se habilitan en ese orden.</p>
    @if (mensaje()) { <p class="mensaje exito" role="status">{{ mensaje() }}</p> }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }

    <table class="adaptable">
      <thead><tr><th>Hora</th><th>Espacio</th><th>Depto.</th><th>Código</th><th>Estado</th><th>Acción</th></tr></thead>
      <tbody>
        @for (f of filas(); track f.id) {
          <tr>
            <td data-etiqueta="Hora">{{ horario(f.inicio, f.fin) }}</td>
            <td data-etiqueta="Espacio">{{ f.espacio }}</td>
            <td data-etiqueta="Depto."><strong>{{ f.departamento }}</strong></td>
            <td data-etiqueta="Código">{{ f.codigo }}</td>
            <td data-etiqueta="Estado"><span class="estado" [class]="'estado ' + f.situacion">{{ situacion[f.situacion] }}</span></td>
            <td data-etiqueta="Acción" class="acciones-celda">
              @if (f.situacion === 'devuelto') {
                <button type="button" class="texto" (click)="verRegistro(f)">Ver registro</button>
              } @else if (f.situacion !== 'inasistencia') {
                <div class="botones">
                  <button type="button" class="secundario" [disabled]="f.situacion !== 'pendiente'" (click)="entregar(f)"
                          [title]="f.situacion !== 'pendiente' ? 'La entrega ya está registrada' : 'Registrar la entrega del espacio'">Entrega</button>
                  <button type="button" class="secundario" [disabled]="f.situacion !== 'entregado'" (click)="abrirDevolucion(f, false)"
                          [title]="f.situacion === 'pendiente' ? 'Primero registra la entrega' : 'Registrar la devolución'"
                          [attr.aria-describedby]="f.situacion === 'pendiente' ? 'ayuda-orden' : null">Devolución</button>
                  <button type="button" class="secundario" [disabled]="f.situacion !== 'entregado'" (click)="abrirDevolucion(f, true)"
                          [title]="f.situacion === 'pendiente' ? 'Primero registra la entrega' : 'Registrar la devolución con daño'"
                          [attr.aria-describedby]="f.situacion === 'pendiente' ? 'ayuda-orden' : null">Registrar daño</button>
                </div>
              }
            </td>
          </tr>
        } @empty {
          <tr><td colspan="6">No hay reservas para este día.</td></tr>
        }
      </tbody>
    </table>
    <p id="ayuda-orden" class="ayuda">Devolución y Registrar daño se habilitan después de registrar la entrega.
      El daño debe describirse y puede llevar una foto (JPG o PNG de hasta 2 MB).</p>

    @if (devolucion(); as d) {
      <div class="fondo-modal">
        <form class="modal" role="dialog" aria-modal="true" aria-labelledby="titulo-dev" (ngSubmit)="guardarDevolucion()">
          <h2 id="titulo-dev">{{ dano ? 'Registrar daño' : 'Registrar devolución' }} · {{ d.espacio }}</h2>
          <p class="ayuda">{{ d.espacio }} · {{ d.departamento }} · {{ horario(d.inicio, d.fin) }}</p>
          @if (errorModal()) { <p class="mensaje error" role="alert">{{ errorModal() }}</p> }
          <p>Hora de devolución: <strong>{{ horaActual() }}</strong></p>
          <label class="casilla campo"><input type="checkbox" name="dano" [(ngModel)]="dano"> Se detectaron daños</label>
          @if (dano) {
            <div class="campo">
              <label for="detalle">Descripción del daño (obligatoria)</label>
              <textarea id="detalle" name="detalle" [(ngModel)]="detalle" maxlength="500" required aria-describedby="ayuda-detalle"></textarea>
              <small id="ayuda-detalle" class="ayuda">Hasta 500 caracteres (mínimo 10).</small>
            </div>
            <div class="campo">
              <label for="foto">Foto (opcional, JPG o PNG, máximo 2 MB)</label>
              <input id="foto" type="file" accept="image/jpeg,image/png" (change)="elegirFoto($event)">
            </div>
          }
          <div class="acciones">
            <button type="button" class="secundario" (click)="devolucion.set(null)">Cancelar</button>
            <button type="submit" [disabled]="guardando()">{{ dano ? 'Guardar devolución con daño' : 'Guardar devolución' }}</button>
          </div>
          @if (dano) { <p class="ayuda">Se avisará al administrador.</p> }
        </form>
      </div>
    }

    @if (registro(); as r) {
      <div class="fondo-modal">
        <div class="modal" role="dialog" aria-modal="true" aria-labelledby="titulo-reg">
          <h2 id="titulo-reg">Registro de uso · {{ r.reserva.codigo }}</h2>
          <p class="ayuda">{{ r.reserva.espacio }} · {{ r.reserva.departamento }} · {{ horario(r.reserva.inicio, r.reserva.fin) }}</p>
          @if (r.registro; as g) {
            <ul>
              <li>Entrega: {{ g.entrega_en ? fechaHora(g.entrega_en) : '—' }} (conserje {{ g.conserje }})</li>
              <li>Devolución: {{ g.devolucion_en ? fechaHora(g.devolucion_en) : '—' }}</li>
              <li>Daño: {{ g.dano ? 'sí' : 'no' }}</li>
            </ul>
            @if (g.dano_detalle) { <p class="tarjeta">{{ g.dano_detalle }}</p> }
            @if (fotoUrl()) { <img class="foto" [src]="fotoUrl()" alt="Foto del daño"> }
            @else if (g.foto_clave) { <button type="button" class="secundario" (click)="verFoto(g.foto_clave)">Ver foto</button> }
          }
          <div class="acciones"><button type="button" (click)="registro.set(null)">Cerrar</button></div>
        </div>
      </div>
    }
  `,
  styles: `
    .encabezado { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 8px; }
    .fecha { max-width: 260px; }
    .botones { display: flex; flex-wrap: wrap; gap: 8px; } .botones button { min-height: 40px; padding: 6px 12px; }
    .foto { max-width: 100%; border-radius: 8px; }
  `,
})
export class Agenda implements OnInit {
  private api = inject(Api);
  private http = inject(HttpClient);
  protected sesion = inject(Sesion);
  protected fecha = signal(hoy());
  protected titulo = signal(textoDiaDeFecha(hoy()));
  protected filas = signal<FilaAgenda[]>([]);
  protected mensaje = signal('');
  protected error = signal('');
  protected devolucion = signal<FilaAgenda | null>(null);
  protected registro = signal<Registro | null>(null);
  protected fotoUrl = signal('');
  protected errorModal = signal('');
  protected guardando = signal(false);
  protected horaActual = signal('');
  protected dano = false;
  protected detalle = '';
  private foto: File | null = null;
  protected situacion = SITUACION;
  protected horario = textoHorario;
  protected fechaHora = textoFechaHora;

  ngOnInit(): Promise<void> {
    return this.cargar();
  }

  private async cargar(): Promise<void> {
    try {
      this.filas.set(await this.api.get<FilaAgenda[]>('/agenda', { fecha: this.fecha() }));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected cambiarFecha(f: string): void {
    if (!f) return;
    this.fecha.set(f);
    this.titulo.set(textoDiaDeFecha(f));
    void this.cargar();
  }

  protected async entregar(f: FilaAgenda): Promise<void> {
    this.error.set('');
    try {
      await this.api.post(`/reservas/${f.id}/entrega`);
      this.mensaje.set(`Entrega registrada: ${f.espacio}, departamento ${f.departamento}.`);
      await this.cargar();
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected abrirDevolucion(f: FilaAgenda, conDano: boolean): void {
    this.dano = conDano;
    this.detalle = '';
    this.foto = null;
    this.errorModal.set('');
    this.horaActual.set(textoHora(new Date().toISOString()));
    this.devolucion.set(f);
  }

  protected elegirFoto(evento: Event): void {
    const archivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
    this.errorModal.set('');
    if (archivo && !['image/jpeg', 'image/png'].includes(archivo.type)) {
      this.errorModal.set('Solo se aceptan fotos JPG o PNG.');
      (evento.target as HTMLInputElement).value = '';
      return;
    }
    if (archivo && archivo.size > MAX_FOTO) {
      this.errorModal.set('La foto supera el máximo de 2 MB.');
      (evento.target as HTMLInputElement).value = '';
      return;
    }
    this.foto = archivo;
  }

  protected async guardarDevolucion(): Promise<void> {
    const f = this.devolucion();
    if (!f) return;
    if (this.dano && this.detalle.trim().length < 10) {
      this.errorModal.set('Describe el daño con al menos 10 caracteres.');
      return;
    }
    this.guardando.set(true);
    try {
      let fotoClave: string | null = null;
      if (this.dano && this.foto) {
        const datos = new FormData();
        datos.append('foto', this.foto);
        fotoClave = (await firstValueFrom(this.http.post<{ clave: string }>(`/api/reservas/${f.id}/fotos`, datos))).clave;
      }
      await this.api.post(`/reservas/${f.id}/devolucion`,
        { dano: this.dano, dano_detalle: this.dano ? this.detalle : null, foto_clave: fotoClave });
      this.mensaje.set(this.dano ? 'Devolución con daño registrada. Se avisó al administrador.' : 'Devolución registrada.');
      this.devolucion.set(null);
      await this.cargar();
    } catch (e) {
      this.errorModal.set(errorApi(e).mensaje);
    } finally {
      this.guardando.set(false);
    }
  }

  protected async verRegistro(f: FilaAgenda): Promise<void> {
    this.fotoUrl.set('');
    try {
      this.registro.set(await this.api.get<Registro>(`/reservas/${f.id}/registro`));
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async verFoto(clave: string): Promise<void> {
    const r = this.registro();
    if (!r) return;
    const id = this.filas().find((x) => x.codigo === r.reserva.codigo)?.id;
    try {
      this.fotoUrl.set((await this.api.get<{ url: string }>(`/reservas/${id}/fotos/${clave}`)).url);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
