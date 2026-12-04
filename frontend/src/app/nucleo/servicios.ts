import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, firstValueFrom, from, switchMap, throwError } from 'rxjs';
import { ErrorApi, Rol, Usuario } from './modelos';

/** Cliente de la API REST (HTTPS y JSON). Las cookies de sesión viajan solas; Angular agrega el
 *  token anti-CSRF (cookie XSRF-TOKEN → cabecera X-XSRF-TOKEN) en las operaciones que cambian datos. */
@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);

  get<T>(url: string, params?: Record<string, string | number | null | undefined>): Promise<T> {
    let p = new HttpParams();
    for (const [k, v] of Object.entries(params ?? {})) if (v !== null && v !== undefined && v !== '') p = p.set(k, v);
    return firstValueFrom(this.http.get<T>('/api' + url, { params: p }));
  }
  post<T>(url: string, cuerpo: unknown = {}): Promise<T> {
    return firstValueFrom(this.http.post<T>('/api' + url, cuerpo));
  }
  put<T>(url: string, cuerpo: unknown): Promise<T> {
    return firstValueFrom(this.http.put<T>('/api' + url, cuerpo));
  }
  patch<T>(url: string, cuerpo: unknown = {}): Promise<T> {
    return firstValueFrom(this.http.patch<T>('/api' + url, cuerpo));
  }
  delete(url: string): Promise<unknown> {
    return firstValueFrom(this.http.delete('/api' + url));
  }
  archivo(url: string, params: Record<string, string>): Promise<Blob> {
    return firstValueFrom(this.http.get('/api' + url, { params, responseType: 'blob' }));
  }
}

export function errorApi(e: unknown): ErrorApi {
  if (e instanceof HttpErrorResponse) {
    if (e.error && typeof e.error === 'object' && 'mensaje' in e.error) return e.error as ErrorApi;
    if (e.status === 0) return { mensaje: 'No hay conexión con el servidor. Revisa tu internet.', codigo: 'red' };
  }
  return { mensaje: 'Ocurrió un error inesperado.', codigo: 'desconocido' };
}

/** Sesión del usuario: el rol lo entrega el servidor después de validar la cuenta. */
@Injectable({ providedIn: 'root' })
export class Sesion {
  private api = inject(Api);
  private router = inject(Router);
  readonly usuario = signal<Usuario | null>(null);
  readonly cargada = signal(false);

  async cargar(): Promise<Usuario | null> {
    try {
      this.usuario.set(await this.api.get<Usuario>('/usuarios/yo'));
    } catch {
      this.usuario.set(null);
    }
    this.cargada.set(true);
    return this.usuario();
  }

  inicio(rol: Rol): string {
    return { residente: '/espacios', conserje: '/agenda', administrador: '/admin/validar', comite: '/reportes' }[rol];
  }

  async salir(motivo?: string): Promise<void> {
    try { await this.api.post('/auth/logout'); } catch { /* la sesión ya no existe */ }
    this.usuario.set(null);
    await this.router.navigate(['/ingresar'], { queryParams: motivo ? { motivo } : {} });
  }

  expiro(): void {
    if (this.usuario()) {
      this.usuario.set(null);
      void this.router.navigate(['/ingresar'], { queryParams: { motivo: 'expirada' } });
    }
  }
}

/** Ventanas de confirmación y de reautenticación. */
@Injectable({ providedIn: 'root' })
export class Dialogos {
  readonly confirmacion = signal<{ titulo: string; texto: string; aceptar: string; resolver: (v: boolean) => void } | null>(null);
  readonly reautenticacion = signal<{ resolver: (v: boolean) => void } | null>(null);

  confirmar(titulo: string, texto: string, aceptar = 'Confirmar'): Promise<boolean> {
    return new Promise((resolver) => this.confirmacion.set({ titulo, texto, aceptar, resolver }));
  }

  reautenticar(): Promise<boolean> {
    return new Promise((resolver) => this.reautenticacion.set({ resolver }));
  }
}

/** 401 por sesión expirada → vuelve al inicio de sesión; 401 por reautenticación → pide la contraseña y reintenta. */
export const interceptorErrores: HttpInterceptorFn = (req, next) => {
  const sesion = inject(Sesion);
  const dialogos = inject(Dialogos);
  return next(req).pipe(catchError((e: unknown) => {
    if (!(e instanceof HttpErrorResponse)) return throwError(() => e);
    // Las descargas (CSV) reciben el error como Blob: se lee como JSON
    const cuerpo = e.error instanceof Blob
      ? from(e.error.text().then((t) => { try { return JSON.parse(t) as ErrorApi; } catch { return null; } }))
      : from(Promise.resolve(e.error as ErrorApi | null));
    return cuerpo.pipe(switchMap((err) => {
      const normalizado = new HttpErrorResponse({ error: err, status: e.status, statusText: e.statusText, url: e.url ?? undefined });
      if (e.status === 401 && err?.codigo === 'reautenticacion_requerida') {
        return from(dialogos.reautenticar()).pipe(switchMap((ok) => (ok ? next(req) : throwError(() => normalizado))));
      }
      if (e.status === 401 && err?.codigo === 'no_autenticado' && !req.url.endsWith('/usuarios/yo')) sesion.expiro();
      return throwError(() => normalizado);
    }));
  }));
};

/** Guarda de rutas: menú y pantallas según el rol validado en el servidor. */
export function rolGuard(...roles: Rol[]): CanActivateFn {
  return async (_ruta, estado) => {
    const sesion = inject(Sesion);
    const router = inject(Router);
    const usuario = sesion.cargada() ? sesion.usuario() : await sesion.cargar();
    if (!usuario) return router.createUrlTree(['/ingresar'], { queryParams: { volver: estado.url } });
    return roles.length === 0 || roles.includes(usuario.rol) ? true : router.createUrlTree(['/acceso-denegado']);
  };
}
