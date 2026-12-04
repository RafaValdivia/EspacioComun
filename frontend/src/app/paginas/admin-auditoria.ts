import { Component } from '@angular/core';
import { TablaAuditoria } from '../componentes/tabla-auditoria';

/** RNF03 · Registro de auditoría de las acciones administrativas (usuario, fecha, acción y detalle). */
@Component({
  selector: 'app-admin-auditoria',
  imports: [TablaAuditoria],
  template: `
    <h1>Auditoría</h1>
    <p class="ayuda">Inicios de sesión, intentos fallidos, cambios de reglas, bloqueos, validaciones y registros de
      conserjería, con el valor anterior y el nuevo de cada cambio.</p>
    <app-tabla-auditoria [limite]="200" />
  `,
})
export class AdminAuditoria {}
