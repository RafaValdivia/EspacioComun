import { Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, errorApi } from '../nucleo/servicios';

/** RF02 · Recuperar la contraseña: el mensaje es el mismo exista o no la cuenta. */
@Component({
  selector: 'app-recuperar',
  imports: [FormsModule, RouterLink],
  template: `
    <h1>Recuperar contraseña</h1>
    @if (mensaje()) {
      <p class="mensaje exito" role="status">{{ mensaje() }}</p>
    } @else {
      @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
      <form class="tarjeta" (ngSubmit)="enviar()">
        <p>Te enviaremos un enlace de un solo uso, válido por 30 minutos.</p>
        <div class="campo">
          <label for="correo">Correo</label>
          <input id="correo" name="correo" type="email" [(ngModel)]="correo" autocomplete="email" required>
        </div>
        <button type="submit">Enviar enlace</button>
      </form>
    }
    <a routerLink="/ingresar">Volver al inicio de sesión</a>
  `,
})
export class Recuperar {
  private api = inject(Api);
  protected correo = '';
  protected mensaje = signal('');
  protected error = signal('');

  protected async enviar(): Promise<void> {
    try {
      this.mensaje.set((await this.api.post<{ mensaje: string }>('/auth/recuperar', { correo: this.correo })).mensaje);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}

@Component({
  selector: 'app-restablecer',
  imports: [FormsModule, RouterLink],
  template: `
    <h1>Crear una nueva contraseña</h1>
    @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
    <form class="tarjeta" (ngSubmit)="enviar()">
      <div class="campo">
        <label for="nueva">Nueva contraseña (mínimo 12 caracteres)</label>
        <input id="nueva" name="nueva" type="password" [(ngModel)]="nueva" autocomplete="new-password"
               minlength="12" maxlength="64" required>
      </div>
      <button type="submit">Guardar contraseña</button>
    </form>
    <a routerLink="/recuperar">Pedir un enlace nuevo</a>
  `,
})
export class Restablecer {
  private api = inject(Api);
  private router = inject(Router);
  readonly token = input<string>('');
  protected nueva = '';
  protected error = signal('');

  protected async enviar(): Promise<void> {
    try {
      await this.api.post('/auth/restablecer', { token: this.token(), contrasena: this.nueva });
      await this.router.navigate(['/ingresar'], { queryParams: { motivo: 'contrasena' } });
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
