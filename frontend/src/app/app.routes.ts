import { Routes } from '@angular/router';
import { rolGuard } from './nucleo/servicios';

/** Mapa del sitio y navegación por perfil (Informe Unidad 2, figura 9). */
export const routes: Routes = [
  { path: '', pathMatch: 'full', loadComponent: () => import('./paginas/inicio').then((m) => m.Inicio) },
  // Pantallas sin sesión
  { path: 'ingresar', title: 'Iniciar sesión · EspacioComún', loadComponent: () => import('./paginas/ingresar').then((m) => m.Ingresar) },
  { path: 'solicitar-cuenta', title: 'Solicitar cuenta · EspacioComún', loadComponent: () => import('./paginas/solicitar-cuenta').then((m) => m.SolicitarCuenta) },
  { path: 'recuperar', title: 'Recuperar contraseña · EspacioComún', loadComponent: () => import('./paginas/recuperar').then((m) => m.Recuperar) },
  { path: 'restablecer', title: 'Nueva contraseña · EspacioComún', loadComponent: () => import('./paginas/recuperar').then((m) => m.Restablecer) },
  // Residente
  { path: 'espacios', title: 'Espacios · EspacioComún', canActivate: [rolGuard('residente')], loadComponent: () => import('./paginas/catalogo').then((m) => m.Catalogo) },
  { path: 'espacios/:id', title: 'Calendario · EspacioComún', canActivate: [rolGuard('residente', 'conserje')], loadComponent: () => import('./paginas/calendario').then((m) => m.Calendario) },
  { path: 'reservar', title: 'Confirmar reserva · EspacioComún', canActivate: [rolGuard('residente', 'conserje')], loadComponent: () => import('./paginas/confirmar').then((m) => m.Confirmar) },
  { path: 'mis-reservas', title: 'Mis reservas · EspacioComún', canActivate: [rolGuard('residente')], loadComponent: () => import('./paginas/mis-reservas').then((m) => m.MisReservas) },
  { path: 'cancelar', title: 'Cancelar reserva · EspacioComún', canActivate: [rolGuard('residente')], loadComponent: () => import('./paginas/cancelar-enlace').then((m) => m.CancelarEnlace) },
  // Todos los roles
  { path: 'mis-datos', title: 'Mis datos · EspacioComún', canActivate: [rolGuard()], loadComponent: () => import('./paginas/mis-datos').then((m) => m.MisDatos) },
  // Conserje
  { path: 'agenda', title: 'Agenda del día · EspacioComún', canActivate: [rolGuard('conserje')], loadComponent: () => import('./paginas/agenda').then((m) => m.Agenda) },
  { path: 'reserva-presencial', title: 'Reserva presencial · EspacioComún', canActivate: [rolGuard('conserje')], data: { presencial: true }, loadComponent: () => import('./paginas/catalogo').then((m) => m.Catalogo) },
  // Administrador
  { path: 'admin/validar', title: 'Validar residentes · EspacioComún', canActivate: [rolGuard('administrador')], loadComponent: () => import('./paginas/admin-validar').then((m) => m.AdminValidar) },
  { path: 'admin/reglas', title: 'Reglas de uso · EspacioComún', canActivate: [rolGuard('administrador')], loadComponent: () => import('./paginas/admin-reglas').then((m) => m.AdminReglas) },
  { path: 'admin/espacios', title: 'Espacios · EspacioComún', canActivate: [rolGuard('administrador')], loadComponent: () => import('./paginas/admin-espacios').then((m) => m.AdminEspacios) },
  { path: 'admin/danos', title: 'Daños · EspacioComún', canActivate: [rolGuard('administrador')], loadComponent: () => import('./paginas/admin-danos').then((m) => m.AdminDanos) },
  { path: 'admin/auditoria', title: 'Auditoría · EspacioComún', canActivate: [rolGuard('administrador')], loadComponent: () => import('./paginas/admin-auditoria').then((m) => m.AdminAuditoria) },
  // Administrador y comité
  { path: 'reportes', title: 'Reportes de uso · EspacioComún', canActivate: [rolGuard('administrador', 'comite')], loadComponent: () => import('./paginas/reportes').then((m) => m.Reportes) },
  { path: 'acceso-denegado', title: 'Acceso denegado · EspacioComún', loadComponent: () => import('./paginas/acceso-denegado').then((m) => m.AccesoDenegado) },
  { path: '**', redirectTo: '' },
];
