import { Component, computed, effect, ElementRef, inject, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Rol } from './nucleo/modelos';
import { Api, Dialogos, errorApi, Sesion } from './nucleo/servicios';

const MENUS: Record<Rol, { ruta: string; texto: string }[]> = {
  residente: [
    { ruta: '/espacios', texto: 'Espacios' },
    { ruta: '/mis-reservas', texto: 'Mis reservas' },
    { ruta: '/mis-datos', texto: 'Mis datos' },
  ],
  conserje: [
    { ruta: '/agenda', texto: 'Agenda del día' },
    { ruta: '/reserva-presencial', texto: 'Reserva presencial' },
    { ruta: '/mis-datos', texto: 'Mis datos' },
  ],
  administrador: [
    { ruta: '/admin/validar', texto: 'Validar residentes' },
    { ruta: '/admin/reglas', texto: 'Reglas de uso' },
    { ruta: '/admin/espacios', texto: 'Espacios' },
    { ruta: '/admin/danos', texto: 'Daños' },
    { ruta: '/admin/auditoria', texto: 'Auditoría' },
    { ruta: '/reportes', texto: 'Reportes' },
    { ruta: '/mis-datos', texto: 'Mis datos' },
  ],
  comite: [
    { ruta: '/reportes', texto: 'Reportes' },
    { ruta: '/mis-datos', texto: 'Mis datos' },
  ],
};

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, FormsModule],
  template: `
    <a class="saltar" href="#contenido">Saltar al contenido</a>
    <header class="barra">
      <a class="marca" [routerLink]="inicio()">EspacioComún</a>
      @if (sesion.usuario(); as u) {
        <nav aria-label="Menú principal">
          @for (m of menu(); track m.ruta) {
            <a class="opcion" [routerLink]="m.ruta" routerLinkActive="activa" ariaCurrentWhenActive="page">{{ m.texto }}</a>
          }
          <button type="button" class="opcion" (click)="sesion.salir()">Salir</button>
        </nav>
      }
    </header>
    <main id="contenido" tabindex="-1">
      <router-outlet />
    </main>
    <footer class="pie ayuda">EspacioComún · Reserva de espacios comunes del condominio</footer>

    @if (dialogos.confirmacion(); as c) {
      <div class="fondo-modal">
        <div class="modal" role="dialog" aria-modal="true" aria-labelledby="titulo-confirmacion">
          <h2 id="titulo-confirmacion">{{ c.titulo }}</h2>
          <p>{{ c.texto }}</p>
          <div class="acciones">
            <button type="button" class="secundario" (click)="cerrarConfirmacion(false)">Cancelar</button>
            <button type="button" #aceptarConfirmacion (click)="cerrarConfirmacion(true)">{{ c.aceptar }}</button>
          </div>
        </div>
      </div>
    }

    @if (dialogos.reautenticacion()) {
      <div class="fondo-modal">
        <form class="modal" role="dialog" aria-modal="true" aria-labelledby="titulo-reaut" (ngSubmit)="reautenticar()">
          <h2 id="titulo-reaut">Confirma tu identidad</h2>
          <p>Por seguridad, vuelve a ingresar tu contraseña para continuar.</p>
          @if (errorReaut()) { <p class="mensaje error" role="alert">{{ errorReaut() }}</p> }
          <div class="campo">
            <label for="reaut-contrasena">Contraseña</label>
            <input id="reaut-contrasena" #campoReaut type="password" name="contrasena" [(ngModel)]="contrasenaReaut"
                   autocomplete="current-password" required>
          </div>
          @if (sesion.usuario()?.totp_activo) {
            <div class="campo">
              <label for="reaut-codigo">Código de doble factor (6 dígitos)</label>
              <input id="reaut-codigo" name="codigo" [(ngModel)]="codigoReaut" inputmode="numeric"
                     autocomplete="one-time-code" maxlength="6" required>
            </div>
          }
          <div class="acciones">
            <button type="button" class="secundario" (click)="cerrarReaut(false)">Cancelar</button>
            <button type="submit">Continuar</button>
          </div>
        </form>
      </div>
    }
  `,
  styles: `
    .barra { background: var(--rojo); color: #fff; display: flex; align-items: center; justify-content: space-between;
             flex-wrap: wrap; gap: 8px 16px; padding: 12px 24px; }
    .marca { color: #fff; font-size: 22px; font-weight: 700; text-decoration: none; }
    nav { display: flex; flex-wrap: wrap; gap: 8px; }
    .opcion { color: #fff; background: transparent; border: 2px solid #fff; border-radius: var(--radio-boton);
              min-height: 40px; padding: 6px 14px; text-decoration: none; display: inline-flex; align-items: center; }
    .opcion.activa { background: #fff; color: var(--rojo); font-weight: 700; }
    main { max-width: 960px; margin: 0 auto; padding: 24px 16px; outline: none; }
    .pie { max-width: 960px; margin: 0 auto; padding: 16px; }
    @media (max-width: 640px) { .barra { padding: 12px 16px; } nav { width: 100%; } }
  `,
})
export class App {
  protected sesion = inject(Sesion);
  protected dialogos = inject(Dialogos);
  private api = inject(Api);
  protected menu = computed(() => {
    const u = this.sesion.usuario();
    return u ? MENUS[u.rol] : [];
  });
  protected inicio = computed(() => {
    const u = this.sesion.usuario();
    return u ? this.sesion.inicio(u.rol) : '/ingresar';
  });
  protected contrasenaReaut = '';
  protected codigoReaut = '';
  protected errorReaut = signal('');
  private aceptarConfirmacion = viewChild<ElementRef<HTMLButtonElement>>('aceptarConfirmacion');
  private campoReaut = viewChild<ElementRef<HTMLInputElement>>('campoReaut');

  constructor() {
    void this.sesion.cargar();
    effect(() => this.aceptarConfirmacion()?.nativeElement.focus());
    effect(() => this.campoReaut()?.nativeElement.focus());
  }

  protected cerrarConfirmacion(valor: boolean): void {
    this.dialogos.confirmacion()?.resolver(valor);
    this.dialogos.confirmacion.set(null);
  }

  protected async reautenticar(): Promise<void> {
    try {
      await this.api.post('/auth/reautenticar', { contrasena: this.contrasenaReaut, codigo: this.codigoReaut || null });
      this.cerrarReaut(true);
    } catch (e) {
      this.errorReaut.set(errorApi(e).mensaje);
    }
  }

  protected cerrarReaut(valor: boolean): void {
    this.dialogos.reautenticacion()?.resolver(valor);
    this.dialogos.reautenticacion.set(null);
    this.contrasenaReaut = '';
    this.codigoReaut = '';
    this.errorReaut.set('');
  }
}
