"""Configuración por ambiente (ECS-09: secretos en variables de entorno, nunca en el repositorio)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time
from functools import lru_cache
from zoneinfo import ZoneInfo


def _bool(nombre: str, defecto: bool) -> bool:
    valor = os.getenv(nombre)
    if valor is None:
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes"}


def _lista(nombre: str, defecto: str) -> list[str]:
    return [x.strip() for x in os.getenv(nombre, defecto).split(",") if x.strip()]


@dataclass(frozen=True)
class Configuracion:
    entorno: str = field(default_factory=lambda: os.getenv("ENTORNO", "desarrollo"))
    database_url: str = field(default_factory=lambda: os.getenv(
        "DATABASE_URL", "postgresql+psycopg://espaciocomun_app:espaciocomun_app@localhost:5432/espaciocomun"))
    url_publica: str = field(default_factory=lambda: os.getenv("URL_PUBLICA", "http://localhost:8080").rstrip("/"))
    origenes_permitidos: list[str] = field(default_factory=lambda: _lista(
        "ORIGENES_PERMITIDOS", "http://localhost:8080,http://localhost:4200"))
    clave_secreta: str = field(default_factory=lambda: os.getenv("CLAVE_SECRETA", ""))
    clave_cifrado_totp: str = field(default_factory=lambda: os.getenv("CLAVE_CIFRADO_TOTP", ""))
    token_tareas: str = field(default_factory=lambda: os.getenv("TOKEN_TAREAS", ""))
    cookie_segura: bool = field(default_factory=lambda: _bool("COOKIE_SEGURA", True))
    zona: ZoneInfo = field(default_factory=lambda: ZoneInfo(os.getenv("ZONA_HORARIA", "America/Santiago")))
    turnos_conserjeria: list[time] = field(default_factory=lambda: [
        time.fromisoformat(x) for x in _lista("TURNOS_CONSERJERIA", "08:00,20:00")])
    # Correo transaccional (SMTP con TLS en el puerto 587)
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_puerto: int = field(default_factory=lambda: int(os.getenv("SMTP_PUERTO", "587")))
    smtp_usuario: str = field(default_factory=lambda: os.getenv("SMTP_USUARIO", ""))
    smtp_contrasena: str = field(default_factory=lambda: os.getenv("SMTP_CONTRASENA", ""))
    smtp_tls: bool = field(default_factory=lambda: _bool("SMTP_TLS", True))
    correo_remitente: str = field(default_factory=lambda: os.getenv(
        "CORREO_REMITENTE", "EspacioComún <no-responder@espaciocomun.cl>"))
    # Almacenamiento de objetos para fotos de daños (bucket privado)
    almacenamiento: str = field(default_factory=lambda: os.getenv("ALMACENAMIENTO", "local"))
    almacenamiento_dir: str = field(default_factory=lambda: os.getenv("ALMACENAMIENTO_DIR", "/datos/objetos"))
    gcs_bucket: str = field(default_factory=lambda: os.getenv("GCS_BUCKET", ""))

    # Políticas del informe (tabla 33)
    minutos_inactividad: int = 30
    minutos_reautenticacion: int = 15
    minutos_bloqueo: int = 15
    intentos_maximos: int = 5
    intentos_login_por_minuto_ip: int = 10
    minutos_enlace_recuperacion: int = 30
    minutos_url_firmada: int = 10
    horas_lista_espera: int = 2
    bytes_maximos_foto: int = 2 * 1024 * 1024

    def validar(self) -> None:
        faltantes = [n for n, v in (("CLAVE_SECRETA", self.clave_secreta),
                                    ("CLAVE_CIFRADO_TOTP", self.clave_cifrado_totp),
                                    ("TOKEN_TAREAS", self.token_tareas)) if not v]
        if faltantes:
            raise RuntimeError("Faltan variables de entorno: " + ", ".join(faltantes))


@lru_cache
def config() -> Configuracion:
    c = Configuracion()
    c.validar()
    return c
