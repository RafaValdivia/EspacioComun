"""Cabeceras de seguridad, verificación del origen y límite de solicitudes.

* CSP sin scripts en línea, HSTS y X-Content-Type-Options (A02, A04, ECS-03).
* Verificación del origen en las operaciones que cambian datos (CSRF).
* Límite de solicitudes por IP y por sesión; el inicio de sesión acepta como
  máximo 10 intentos por minuto desde una misma IP (tabla 33) y responde 429.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..config import config

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: https:; connect-src 'self'; font-src 'self'; object-src 'none'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


class Limitador:
    """Ventana deslizante de 60 segundos en memoria (por instancia de la API)."""

    def __init__(self) -> None:
        self._eventos: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def permitir(self, clave: str, maximo: int, ventana: float = 60.0) -> bool:
        ahora = time.monotonic()
        with self._lock:
            cola = self._eventos[clave]
            while cola and ahora - cola[0] > ventana:
                cola.popleft()
            if len(cola) >= maximo:
                return False
            cola.append(ahora)
            return True

    def reiniciar(self) -> None:
        with self._lock:
            self._eventos.clear()


limitador = Limitador()
LIMITE_GENERAL_IP = 300        # solicitudes por minuto desde una IP
LIMITE_GENERAL_SESION = 180    # solicitudes por minuto por sesión


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


class SeguridadMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        ruta = request.url.path
        ip = _ip(request)
        es_tarea = ruta.startswith("/api/tareas/")

        if not es_tarea:
            if ruta in ("/api/auth/login", "/api/auth/segundo-factor", "/api/auth/reautenticar") \
                    and request.method == "POST":
                if not limitador.permitir(f"login:{ip}", config().intentos_login_por_minuto_ip):
                    return self._demasiadas()
            if not limitador.permitir(f"ip:{ip}", LIMITE_GENERAL_IP):
                return self._demasiadas()
            sesion = request.cookies.get("ec_sesion")
            if sesion and not limitador.permitir(f"sesion:{sesion[:16]}", LIMITE_GENERAL_SESION):
                return self._demasiadas()

            # Verificación del origen: una operación que cambia datos debe venir del dominio propio
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                origen = request.headers.get("origin")
                if origen and origen.rstrip("/") not in config().origenes_permitidos:
                    return self._agregar(JSONResponse(status_code=403, content={
                        "mensaje": "Acceso denegado (403).", "codigo": "origen_no_permitido"}))

        respuesta = await call_next(request)
        return self._agregar(respuesta)

    @staticmethod
    def _demasiadas() -> Response:
        return SeguridadMiddleware._agregar(JSONResponse(status_code=429, headers={"Retry-After": "60"}, content={
            "mensaje": "Demasiadas solicitudes. Espera un minuto e inténtalo otra vez.", "codigo": "limite"}))

    @staticmethod
    def _agregar(respuesta: Response) -> Response:
        h = respuesta.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Cache-Control", "no-store")
        return respuesta
