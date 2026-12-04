import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Departamento } from '../nucleo/modelos';
import { Api, errorApi } from '../nucleo/servicios';

/** HU04 · Registro con consentimiento: la cuenta queda «Pendiente» hasta que el administrador la valide. */
@Component({
  selector: 'app-solicitar-cuenta',
  imports: [FormsModule, RouterLink],
  template: `
    <h1>Crear cuenta</h1>
    @if (listo()) {
      <div class="mensaje exito" role="status">
        <strong>Tu cuenta quedará pendiente</strong> hasta que la administración valide tu departamento.
        Te avisaremos por correo.
      </div>
      <a class="boton secundario" routerLink="/ingresar">Volver al inicio de sesión</a>
    } @else {
      @if (error()) { <p class="mensaje error" role="alert">{{ error() }}</p> }
      <form class="tarjeta" (ngSubmit)="enviar()">
        <div class="campo">
          <label for="nombre">Nombre completo</label>
          <input id="nombre" name="nombre" [(ngModel)]="datos.nombre" autocomplete="name" maxlength="100" required>
        </div>
        <div class="campo">
          <label for="correo">Correo electrónico</label>
          <input id="correo" name="correo" type="email" [(ngModel)]="datos.correo" autocomplete="email" maxlength="120" required>
        </div>
        <div class="campo">
          <label for="telefono">Teléfono (opcional)</label>
          <input id="telefono" name="telefono" type="tel" [(ngModel)]="datos.telefono" autocomplete="tel" maxlength="15">
        </div>
        <div class="campo">
          <label for="departamento">Torre y departamento</label>
          <select id="departamento" name="departamento" [(ngModel)]="datos.departamento_id" required>
            <option value="" disabled>Elige tu departamento</option>
            @for (d of departamentos(); track d.id) {
              <option [value]="d.id">{{ d.torre ? 'Torre ' + d.torre + ' · ' : '' }}{{ d.numero }}</option>
            }
          </select>
        </div>
        <fieldset class="campo">
          <legend>Soy</legend>
          <label class="casilla"><input type="radio" name="tipo" value="propietario" [(ngModel)]="datos.tipo_residente"> Propietario</label>
          <label class="casilla"><input type="radio" name="tipo" value="arrendatario" [(ngModel)]="datos.tipo_residente"> Arrendatario</label>
        </fieldset>
        <div class="campo">
          <label for="contrasena">Contraseña (mínimo 12 caracteres)</label>
          <input id="contrasena" name="contrasena" type="password" [(ngModel)]="datos.contrasena"
                 autocomplete="new-password" minlength="12" maxlength="64" required aria-describedby="ayuda-clave">
          <small id="ayuda-clave" class="ayuda">Puedes usar una frase con espacios. Se rechazan contraseñas filtradas.</small>
        </div>
        <div class="campo">
          <label class="casilla">
            <input type="checkbox" name="acepta" [(ngModel)]="datos.acepta_tratamiento_datos" required>
            <span>Acepto el tratamiento de mis datos para gestionar reservas.
              <button type="button" class="texto" (click)="verFinalidad.set(!verFinalidad())" [attr.aria-expanded]="verFinalidad()">Ver finalidad</button>
            </span>
          </label>
          @if (verFinalidad()) {
            <div class="mensaje info">
              EspacioComún guarda tu nombre, departamento, correo y teléfono solo para gestionar las reservas de los
              espacios comunes del condominio (Ley 19.628 y Ley 21.719). Los demás residentes nunca ven tu nombre ni tu
              departamento. En «Mis datos» puedes ver y corregir tus datos y pedir su eliminación.
            </div>
          }
        </div>
        <button type="submit" [disabled]="enviando()">Enviar solicitud</button>
      </form>
      <div class="mensaje info">Tu cuenta quedará pendiente hasta que la administración valide tu departamento.
        Te avisaremos por correo.</div>
    }
  `,
  styles: `fieldset { border: 0; padding: 0; } legend { font-weight: 600; margin-bottom: 8px; } .casilla { margin-bottom: 8px; }`,
})
export class SolicitarCuenta implements OnInit {
  private api = inject(Api);
  protected departamentos = signal<Departamento[]>([]);
  protected error = signal('');
  protected enviando = signal(false);
  protected listo = signal(false);
  protected verFinalidad = signal(false);
  protected datos = { nombre: '', correo: '', telefono: '', departamento_id: '', tipo_residente: 'propietario',
    contrasena: '', acepta_tratamiento_datos: false };

  async ngOnInit(): Promise<void> {
    this.departamentos.set(await this.api.get<Departamento[]>('/auth/departamentos'));
  }

  protected async enviar(): Promise<void> {
    this.error.set('');
    if (this.datos.contrasena.length < 12) { this.error.set('La contraseña debe tener al menos 12 caracteres.'); return; }
    if (!this.datos.acepta_tratamiento_datos) { this.error.set('Debes aceptar el tratamiento de tus datos.'); return; }
    if (!this.datos.departamento_id) { this.error.set('Elige tu torre y departamento.'); return; }
    this.enviando.set(true);
    try {
      await this.api.post('/auth/registro', { ...this.datos, telefono: this.datos.telefono || null });
      this.listo.set(true);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    } finally {
      this.enviando.set(false);
    }
  }
}
