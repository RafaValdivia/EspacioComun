"""Fixtures de las pruebas de la API contra PostgreSQL."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from typing import Any, Iterator
from uuid import UUID

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import config
from app.main import app
from app.seguridad import contrasenas, tokens
from app.seguridad.middleware import limitador
from app.servicios import correo

if not os.environ.get("DATABASE_URL_MIGRACIONES"):
    pytest.skip("Pruebas de integración: falta DATABASE_URL_MIGRACIONES", allow_module_level=True)

TOTP_ADMIN = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
CLAVE = "Clave-de-prueba-2026"
_HASH = contrasenas.hashear(CLAVE)
TABLAS = ("lista_espera, token_un_uso, sesion, registro_uso, auditoria, bloqueo, reserva, regla_espacio, "
          "espacio, usuario, departamento, reserva_contador")

dueno = create_engine(os.environ["DATABASE_URL_MIGRACIONES"])


def sql(consulta: str, **params: Any) -> list[dict[str, Any]]:
    with dueno.begin() as conn:
        r = conn.execute(text(consulta), params)
        return [dict(x) for x in r.mappings().all()] if r.returns_rows else []


@pytest.fixture(autouse=True)
def base() -> Iterator[dict[str, Any]]:
    limitador.reiniciar()
    sql(f"TRUNCATE {TABLAS} CASCADE")
    deps = {n: sql("INSERT INTO departamento (torre, numero) VALUES ('A', :n) RETURNING id", n=n)[0]["id"]
            for n in [f"{i}" for i in range(101, 160)]}
    usuarios = {}
    for clave, rol, dep in (("residente", "residente", "101"), ("residente2", "residente", "102"),
                            ("conserje", "conserje", None), ("admin", "administrador", None),
                            ("comite", "comite", None)):
        usuarios[clave] = sql("""
            INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado, hash_contrasena,
                                 consentimiento_en, totp_secreto_cifrado, totp_activo)
            VALUES (:d, :n, :c, :r, :t, 'activo', :h, now(), :s, :ta) RETURNING id""",
                              d=deps.get(dep) if dep else None, n=f"Persona {clave}", c=f"{clave}@prueba.test", r=rol,
                              t="propietario" if rol == "residente" else None, h=_HASH,
                              s=tokens.cifrar_secreto(TOTP_ADMIN) if rol == "administrador" else None,
                              ta=rol == "administrador")[0]["id"]
    espacios = {}
    for nombre, tipo, ini, fin, dur, maximo in (("Quincho azotea", "quincho", "10:00", "22:00", 180, 2),
                                                ("Cancha multiuso", "cancha", "09:00", "22:00", 60, 3)):
        espacios[nombre] = sql("""INSERT INTO espacio (nombre, tipo, capacidad) VALUES (:n, :t, 15)
                                   RETURNING id""", n=nombre, t=tipo)[0]["id"]
        sql("""INSERT INTO regla_espacio (espacio_id, hora_inicio, hora_fin, duracion_bloque_min,
                   anticipacion_min_horas, anticipacion_max_dias, max_reservas_semana, plazo_cancelacion_horas,
                   vigente_desde)
               VALUES (:e, :i, :f, :d, 24, 14, :m, 24, now() - interval '30 days')""",
            e=espacios[nombre], i=time.fromisoformat(ini), f=time.fromisoformat(fin), d=dur, m=maximo)
    from app.servicios.reservas import cache
    cache._datos.clear()
    yield {"deps": deps, "usuarios": usuarios, "espacios": espacios}


@pytest.fixture
def correos(monkeypatch: pytest.MonkeyPatch) -> list[correo.Correo]:
    enviados: list[correo.Correo] = []
    monkeypatch.setattr(correo, "enviar", lambda lista: enviados.extend(lista))
    for modulo in ("app.api.auth", "app.api.reservas", "app.api.conserjeria", "app.api.administracion",
                   "app.api.tareas"):
        monkeypatch.setattr(f"{modulo}.correo.enviar", lambda lista: enviados.extend(lista))
    return enviados


class Cliente:
    """Cliente HTTP que envía el token anti-CSRF como lo hace Angular."""

    def __init__(self) -> None:
        self.http = TestClient(app, base_url="http://testserver", raise_server_exceptions=False)

    def _cab(self) -> dict[str, str]:
        token = self.http.cookies.get("XSRF-TOKEN")
        return {"X-XSRF-TOKEN": token} if token else {}

    def get(self, url: str, **kw: Any) -> Any:
        return self.http.get("/api" + url, **kw)

    def post(self, url: str, **kw: Any) -> Any:
        return self.http.post("/api" + url, headers=self._cab() | kw.pop("headers", {}), **kw)

    def put(self, url: str, **kw: Any) -> Any:
        return self.http.put("/api" + url, headers=self._cab(), **kw)

    def patch(self, url: str, **kw: Any) -> Any:
        return self.http.patch("/api" + url, headers=self._cab(), **kw)

    def delete(self, url: str, **kw: Any) -> Any:
        return self.http.delete("/api" + url, headers=self._cab(), **kw)


def ingresar(quien: str) -> Cliente:
    c = Cliente()
    r = c.post("/auth/login", json={"correo": f"{quien}@prueba.test", "contrasena": CLAVE})
    assert r.status_code == 200, r.text
    if r.json().get("requiere_segundo_factor"):
        r = c.post("/auth/segundo-factor", json={"codigo": pyotp.TOTP(TOTP_ADMIN).now()})
        assert r.status_code == 200, r.text
    return c


def dia_futuro(dias: int = 3) -> date:
    return (datetime.now(config().zona) + timedelta(days=dias)).date()


def inicio(dia: date, hora: str) -> str:
    return datetime.combine(dia, time.fromisoformat(hora), tzinfo=config().zona).isoformat()


def uuid(v: Any) -> UUID:
    return v if isinstance(v, UUID) else UUID(str(v))
