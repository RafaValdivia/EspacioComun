import { Component, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Rol } from '../nucleo/modelos';
import { Api, errorApi, Sesion } from '../nucleo/servicios';

type Paso = 'credenciales' | 'codigo' | 'configurar';

/** HU04 · Inicio de sesión con doble factor para el administrador (TOTP de 6 dígitos). */
@Component({
  selector: 'app-ingresar',
  imports: [FormsModule, RouterLink],
  template: `
    <h1>Iniciar sesión</h1>
    @if (motivo() === 'expirada') {
      <p class="mensaje info" role="status">Tu sesión se cerró por seguridad. Vuelve a ingresar.</p>
    }
    @if (motivo() === 'contrasena') {
      <p class="mensaje exito" role="status">Tu contraseña se actualizó. Ingresa con la nueva contraseña.</p>
    }
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }

    <div class="tarjeta">
      @switch (paso()) {
        @case ('credenciales') {
          <form (ngSubmit)="ingresar()">
            <div class="campo">
              <label for="correo">Correo</label>
              <input id="correo" name="correo" type="email" [(ngModel)]="correo" autocomplete="username"
                     placeholder="nombre@correo.cl" required>
            </div>
            <div class="campo">
              <label for="contrasena">Contraseña</label>
              <input id="contrasena" name="contrasena" type="password" [(ngModel)]="contrasena"
                     autocomplete="current-password" required>
            </div>
            <button type="submit" class="ancho" [disabled]="enviando()">Ingresar</button>
          </form>
          <p class="enlaces"><a routerLink="/solicitar-cuenta">Solicitar cuenta</a> · <a routerLink="/recuperar">Recuperar contraseña</a></p>
        }
        @case ('codigo') {
          <form (ngSubmit)="verificar()">
            <p>Ingresa el código de 6 dígitos de tu aplicación autenticadora.</p>
            <div class="campo">
              <label for="codigo">Código de doble factor</label>
              <input id="codigo" name="codigo" [(ngModel)]="codigo" inputmode="numeric" autocomplete="one-time-code"
                     maxlength="7" required>
            </div>
            <button type="submit" class="ancho" [disabled]="enviando()">Verificar</button>
          </form>
        }
        @case ('configurar') {
          <form (ngSubmit)="activar()">
            <h2>Configura el doble factor</h2>
            <p>El doble factor es obligatorio para tu cuenta. Escanea el código con una aplicación autenticadora
               gratuita y escribe el código de 6 dígitos que muestra.</p>
            @if (qr(); as q) {
              <img class="qr" [src]="q.qr" alt="Código QR para la aplicación autenticadora">
              <p class="ayuda">Si no puedes escanearlo, ingresa esta clave: <strong>{{ q.secreto }}</strong></p>
            }
            <div class="campo">
              <label for="codigo-nuevo">Código de 6 dígitos</label>
              <input id="codigo-nuevo" name="codigo" [(ngModel)]="codigo" inputmode="numeric"
                     autocomplete="one-time-code" maxlength="7" required>
            </div>
            <button type="submit" class="ancho" [disabled]="enviando()">Activar y continuar</button>
          </form>
        }
      }
    </div>
    <p class="ayuda">El administrador ingresa con doble factor. La sesión se cierra tras 30 minutos sin actividad.</p>
  `,
  styles: `
    .tarjeta { max-width: 480px; }
    .ancho { width: 100%; }
    .enlaces { margin: 16px 0 0; }
    .qr { display: block; width: 200px; height: 200px; margin: 0 auto 8px; }
  `,
})
export class Ingresar implements OnInit {
  private api = inject(Api);
  private sesion = inject(Sesion);
  private router = inject(Router);
  readonly motivo = input<string>();
  readonly volver = input<string>();
  protected paso = signal<Paso>('credenciales');
  protected error = signal('');
  protected enviando = signal(false);
  protected qr = signal<{ qr: string; secreto: string } | null>(null);
  protected correo = '';
  protected contrasena = '';
  protected codigo = '';

  async ngOnInit(): Promise<void> {
    const u = this.sesion.cargada() ? this.sesion.usuario() : await this.sesion.cargar();
    if (u && !this.motivo()) await this.router.navigateByUrl(this.sesion.inicio(u.rol));
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.error.set('');
    this.enviando.set(true);
    try { await accion(); } catch (e) { this.error.set(errorApi(e).mensaje); } finally { this.enviando.set(false); }
  }

  protected ingresar(): Promise<void> {
    return this.ejecutar(async () => {
      const r = await this.api.post<{ requiere_segundo_factor: boolean; configurar_segundo_factor: boolean; rol: Rol }>(
        '/auth/login', { correo: this.correo, contrasena: this.contrasena });
      this.contrasena = '';
      if (r.configurar_segundo_factor) {
        this.qr.set(await this.api.post<{ qr: string; secreto: string }>('/auth/segundo-factor/configuracion'));
        this.paso.set('configurar');
      } else if (r.requiere_segundo_factor) {
        this.paso.set('codigo');
      } else {
        await this.entrar();
      }
    });
  }

  protected verificar(): Promise<void> {
    return this.ejecutar(async () => {
      await this.api.post('/auth/segundo-factor', { codigo: this.codigo.trim() });
      await this.entrar();
    });
  }

  protected activar(): Promise<void> {
    return this.ejecutar(async () => {
      await this.api.post('/auth/segundo-factor/activar', { codigo: this.codigo.trim() });
      await this.entrar();
    });
  }

  private async entrar(): Promise<void> {
    const u = await this.sesion.cargar();
    if (!u) throw new Error('sin sesión');
    const volver = this.volver();
    await this.router.navigateByUrl(volver && volver.startsWith('/') && !volver.startsWith('//') ? volver
      : this.sesion.inicio(u.rol));
  }
}
