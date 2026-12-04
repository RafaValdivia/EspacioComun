import { Component, inject, OnInit } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Sesion } from '../nucleo/servicios';

/** Redirige al menú que corresponde al rol (validado en el servidor) o al inicio de sesión. */
@Component({
  selector: 'app-inicio',
  imports: [RouterLink],
  template: `<p class="ayuda">Cargando… <a routerLink="/ingresar">Ir al inicio de sesión</a></p>`,
})
export class Inicio implements OnInit {
  private sesion = inject(Sesion);
  private router = inject(Router);

  async ngOnInit(): Promise<void> {
    const u = this.sesion.cargada() ? this.sesion.usuario() : await this.sesion.cargar();
    await this.router.navigateByUrl(u ? this.sesion.inicio(u.rol) : '/ingresar', { replaceUrl: true });
  }
}
