"""Modelos Pydantic: toda entrada se valida en el servidor (tipo, largo, rango y formato), ECS-01.

Se usan listas permitidas (Literal), no listas negras.
"""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

CORREO = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Ingreso(Entrada):
    correo: str = Field(min_length=3, max_length=120)
    contrasena: str = Field(min_length=1, max_length=128)


class Codigo(Entrada):
    codigo: str = Field(pattern=r"^\s*\d{3}\s?\d{3}\s*$")


class Reautenticacion(Entrada):
    contrasena: str = Field(min_length=1, max_length=128)
    codigo: str | None = Field(default=None, max_length=8)


class Registro(Entrada):
    nombre: str = Field(min_length=2, max_length=100)
    correo: str = Field(max_length=120, pattern=CORREO)
    telefono: str | None = Field(default=None, max_length=15, pattern=r"^[0-9+ ]*$")
    departamento_id: UUID
    tipo_residente: Literal["propietario", "arrendatario"]
    contrasena: str = Field(max_length=128)
    acepta_tratamiento_datos: bool


class Recuperacion(Entrada):
    correo: str = Field(min_length=3, max_length=120)


class Restablecer(Entrada):
    token: str = Field(min_length=20, max_length=200)
    contrasena: str = Field(max_length=128)


class MisDatos(Entrada):
    nombre: str = Field(min_length=2, max_length=100)
    correo: str = Field(max_length=120, pattern=CORREO)
    telefono: str | None = Field(default=None, max_length=15, pattern=r"^[0-9+ ]*$")


class CambioContrasena(Entrada):
    actual: str = Field(min_length=1, max_length=128)
    nueva: str = Field(max_length=128)


class ConfirmarContrasena(Entrada):
    contrasena: str = Field(min_length=1, max_length=128)


class ReglaNueva(Entrada):
    hora_inicio: time
    hora_fin: time
    duracion_bloque_min: int = Field(ge=30, le=480)
    anticipacion_min_horas: int = Field(ge=0, le=168)
    anticipacion_max_dias: int = Field(ge=1, le=90)
    max_reservas_semana: int = Field(ge=1, le=14)
    plazo_cancelacion_horas: int = Field(ge=0, le=72)


class EspacioDatos(Entrada):
    nombre: str = Field(min_length=1, max_length=60)
    tipo: Literal["cancha", "quincho", "sala", "piscina", "azotea"]
    capacidad: int = Field(ge=1, le=200)
    descripcion: str | None = Field(default=None, max_length=500)
    foto_url: str | None = Field(default=None, max_length=500)
    activo: bool = True

    @field_validator("foto_url")
    @classmethod
    def _https(cls, v: str | None) -> str | None:
        if v and not v.startswith("https://"):
            raise ValueError("La foto del catálogo debe ser una dirección https://")
        return v or None


class EspacioNuevo(Entrada):
    espacio: EspacioDatos
    regla: ReglaNueva


class ReservaNueva(Entrada):
    espacio_id: UUID
    inicio: datetime
    departamento_id: UUID | None = None   # solo para la reserva presencial de conserjería

    @field_validator("inicio")
    @classmethod
    def _con_zona(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("La fecha y hora deben incluir la zona horaria")
        return v


class ListaEsperaNueva(Entrada):
    espacio_id: UUID
    inicio: datetime


class Devolucion(Entrada):
    dano: bool = False
    dano_detalle: str | None = Field(default=None, max_length=500)
    foto_clave: str | None = Field(default=None, max_length=120,
                                   pattern=r"^danos/[0-9a-f-]{36}/[0-9a-f-]{36}\.(jpg|png)$")


class BloqueoNuevo(Entrada):
    espacio_id: UUID
    inicio: datetime
    fin: datetime
    motivo: str = Field(min_length=3, max_length=200)


class Validacion(Entrada):
    aprobar: bool


class EnlaceCancelacion(Entrada):
    token: str = Field(min_length=20, max_length=200)


class RangoFechas(BaseModel):
    desde: date
    hasta: date
