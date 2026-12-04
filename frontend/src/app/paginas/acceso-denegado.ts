import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Sesion } from '../nucleo/servicios';

@Component({
  selector: 'app-acceso-denegado',
  imports: [RouterLink],
  template: `
    <h1>Acceso denegado (403)</h1>
    <p class="mensaje error" role="alert">Tu rol no tiene permiso para ver esta pantalla.</p>
    <a class="boton" [routerLink]="volver()">Volver a mi inicio</a>
  `,
})
export class AccesoDenegado {
  private sesion = inject(Sesion);
  protected volver = computed(() => {
    const u = this.sesion.usuario();
    return u ? this.sesion.inicio(u.rol) : '/ingresar';
  });
}
