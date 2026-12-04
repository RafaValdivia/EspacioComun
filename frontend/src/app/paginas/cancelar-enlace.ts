import { Component, inject, input, OnInit, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { textoFecha, textoHorario } from '../nucleo/fechas';
import { Reserva } from '../nucleo/modelos';
import { Api, errorApi } from '../nucleo/servicios';

/** HU07 · El enlace del correo solo abre esta pantalla de confirmación; la cancelación se envía desde la
 *  aplicación, con la sesión iniciada y el token anti-CSRF. */
@Component({
  selector: 'app-cancelar-enlace',
  imports: [RouterLink],
  template: `
    <h1>Cancelar reserva</h1>
    @if (error()) {
      <p class="mensaje error" role="alert">{{ error() }}</p>
      <a class="boton secundario" routerLink="/mis-reservas">Ir a Mis reservas</a>
    } @else if (reserva(); as r) {
      <div class="tarjeta">
        <p><strong>{{ r.espacio }}</strong> · Código {{ r.codigo }}</p>
        <p class="capital">{{ fecha(r.inicio) }}, {{ horario(r.inicio, r.fin) }}</p>
        @if (r.estado !== 'confirmada') {
          <p class="mensaje info">Esta reserva ya no está confirmada.</p>
        }
      </div>
      @if (r.estado === 'confirmada') {
        <div class="acciones">
          <button type="button" (click)="cancelar(r)">Confirmar cancelación</button>
          <a class="boton secundario" routerLink="/mis-reservas">No cancelar</a>
        </div>
      }
    } @else {
      <p class="ayuda">Abriendo tu reserva…</p>
    }
  `,
  styles: `.capital { }`,
})
export class CancelarEnlace implements OnInit {
  private api = inject(Api);
  private router = inject(Router);
  readonly token = input<string>('');
  protected reserva = signal<Reserva | null>(null);
  protected error = signal('');
  protected fecha = textoFecha;
  protected horario = textoHorario;

  async ngOnInit(): Promise<void> {
    try {
      this.reserva.set(await this.api.post<Reserva>('/reservas/enlace', { token: this.token() }));
      // El enlace es de un solo uso: se quita de la dirección para que no quede en el historial
      await this.router.navigate([], { queryParams: {}, replaceUrl: true });
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }

  protected async cancelar(r: Reserva): Promise<void> {
    try {
      await this.api.patch(`/reservas/${r.id}/cancelar`);
      await this.router.navigate(['/mis-reservas']);
    } catch (e) {
      this.error.set(errorApi(e).mensaje);
    }
  }
}
