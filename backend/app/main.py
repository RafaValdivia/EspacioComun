"""API REST de EspacioComún (FastAPI). Arquitectura: Informe Unidad 2, sección 3.4."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import administracion, auth, conserjeria, reservas, tareas
from .config import config
from .errores import registrar_manejadores
from .seguridad.middleware import SeguridadMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def crear_app() -> FastAPI:
    c = config()
    documentacion = c.entorno != "produccion"
    app = FastAPI(title="EspacioComún API", version="2.0.0",
                  description="Reserva de espacios comunes para condominios.",
                  docs_url="/api/docs" if documentacion else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if documentacion else None)
    # CORS solo al dominio propio (A02)
    app.add_middleware(CORSMiddleware, allow_origins=c.origenes_permitidos, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "X-XSRF-TOKEN"])
    app.add_middleware(SeguridadMiddleware)
    registrar_manejadores(app)
    for modulo in (auth, reservas, conserjeria, administracion, tareas):
        app.include_router(modulo.router, prefix="/api")

    @app.get("/api/salud", include_in_schema=False)
    def salud() -> dict[str, str]:
        return {"estado": "ok"}

    return app


app = crear_app()
