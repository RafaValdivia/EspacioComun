"""Almacenamiento de objetos para las fotos de daños (Informe Unidad 2, sección 3.6.3).

* Bucket privado: la base solo guarda la clave danos/{reserva_id}/{uuid}.jpg|.png.
* Metadatos del objeto: tipo de contenido, tamaño, hash SHA-256 y conserje_id.
* Lectura con URL firmada que vence en 10 minutos; la URL nunca se guarda.
* Solo JPG o PNG de hasta 2 MB; se verifica el tipo real y se comprime (ECS-12).

Proveedores: "local" (desarrollo y pruebas, carpeta en disco con URL firmada por
la API) y "gcs" (Google Cloud Storage, recomendado en la sección 3.4.6).
"""
from __future__ import annotations

import hashlib
import io
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol
from urllib.parse import quote
from uuid import UUID, uuid4

from PIL import Image, UnidentifiedImageError

from ..config import config
from ..errores import ErrorNegocio
from ..seguridad.tokens import firmar, iguales

TIPOS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png")}


@dataclass(frozen=True)
class FotoProcesada:
    datos: bytes
    extension: str
    tipo_contenido: str


def procesar_foto(datos: bytes) -> FotoProcesada:
    """Verifica el tipo real del archivo y lo comprime; descarta los metadatos EXIF."""
    if len(datos) > config().bytes_maximos_foto:
        raise ErrorNegocio(422, "La foto supera el máximo de 2 MB.", "foto_grande")
    try:
        with Image.open(io.BytesIO(datos)) as img:
            formato = img.format
            if formato not in TIPOS:
                raise ErrorNegocio(422, "Solo se aceptan fotos JPG o PNG.", "foto_tipo")
            img.load()
            salida = io.BytesIO()
            if formato == "JPEG":
                img.convert("RGB").save(salida, "JPEG", quality=82, optimize=True)
            else:
                img.save(salida, "PNG", optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ErrorNegocio(422, "Solo se aceptan fotos JPG o PNG.", "foto_tipo") from exc
    ext, tipo = TIPOS[formato]
    return FotoProcesada(salida.getvalue(), ext, tipo)


def nueva_clave(reserva_id: UUID, extension: str) -> str:
    return f"danos/{reserva_id}/{uuid4()}.{extension}"


class Almacenamiento(Protocol):
    def guardar(self, clave: str, datos: bytes, tipo: str, metadatos: dict[str, str]) -> None: ...
    def borrar(self, clave: str) -> None: ...
    def url_firmada(self, clave: str) -> tuple[str, datetime]: ...
    def listar(self, prefijo: str) -> list[tuple[str, datetime]]: ...


class AlmacenamientoLocal:
    def __init__(self, raiz: str) -> None:
        self.raiz = Path(raiz)

    def _ruta(self, clave: str) -> Path:
        ruta = (self.raiz / clave).resolve()
        if self.raiz.resolve() not in ruta.parents:
            raise ErrorNegocio(400, "Clave inválida.", "clave")
        return ruta

    def guardar(self, clave: str, datos: bytes, tipo: str, metadatos: dict[str, str]) -> None:
        ruta = self._ruta(clave)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)
        ruta.with_name(ruta.name + ".meta.json").write_text(
            json.dumps({"tipo_contenido": tipo, **metadatos}), encoding="utf-8")

    def borrar(self, clave: str) -> None:
        ruta = self._ruta(clave)
        for r in (ruta, ruta.with_name(ruta.name + ".meta.json")):
            r.unlink(missing_ok=True)

    def url_firmada(self, clave: str) -> tuple[str, datetime]:
        vence = datetime.now(timezone.utc) + timedelta(minutes=config().minutos_url_firmada)
        exp = int(vence.timestamp())
        firma = firmar(f"{clave}|{exp}")
        return f"/api/archivos/{quote(clave)}?exp={exp}&firma={firma}", vence

    def listar(self, prefijo: str) -> list[tuple[str, datetime]]:
        base = self.raiz / prefijo
        if not base.exists():
            return []
        return [(str(p.relative_to(self.raiz)).replace("\\", "/"),
                 datetime.fromtimestamp(p.stat().st_mtime, timezone.utc))
                for p in base.rglob("*") if p.is_file() and not p.name.endswith(".meta.json")]

    def leer(self, clave: str, exp: int, firma: str) -> tuple[bytes, str]:
        if exp < time.time() or not iguales(firma, firmar(f"{clave}|{exp}")):
            raise ErrorNegocio(403, "El enlace de la foto venció.", "url_vencida")
        ruta = self._ruta(clave)
        if not ruta.exists():
            raise ErrorNegocio(404, "La foto no existe.", "no_encontrado")
        meta = json.loads(ruta.with_name(ruta.name + ".meta.json").read_text(encoding="utf-8"))
        return ruta.read_bytes(), meta.get("tipo_contenido", "application/octet-stream")


class AlmacenamientoGCS:
    """Bucket privado de Google Cloud Storage con URL firmadas v4."""

    def __init__(self, bucket: str) -> None:
        from google.cloud import storage  # importación diferida: solo en producción
        self.cliente = storage.Client()
        self.bucket = self.cliente.bucket(bucket)

    def guardar(self, clave: str, datos: bytes, tipo: str, metadatos: dict[str, str]) -> None:
        blob = self.bucket.blob(clave)
        blob.metadata = metadatos
        blob.upload_from_string(datos, content_type=tipo)

    def borrar(self, clave: str) -> None:
        self.bucket.blob(clave).delete()

    def url_firmada(self, clave: str) -> tuple[str, datetime]:
        minutos = config().minutos_url_firmada
        vence = datetime.now(timezone.utc) + timedelta(minutes=minutos)
        url = self.bucket.blob(clave).generate_signed_url(version="v4", expiration=timedelta(minutes=minutos),
                                                          method="GET")
        return url, vence

    def listar(self, prefijo: str) -> list[tuple[str, datetime]]:
        return [(b.name, b.time_created) for b in self.cliente.list_blobs(self.bucket, prefix=prefijo)]


_instancia: Almacenamiento | None = None


def almacenamiento() -> Almacenamiento:
    global _instancia
    if _instancia is None:
        c = config()
        _instancia = AlmacenamientoGCS(c.gcs_bucket) if c.almacenamiento == "gcs" \
            else AlmacenamientoLocal(c.almacenamiento_dir)
    return _instancia


def metadatos(datos: bytes, conserje_id: UUID) -> dict[str, str]:
    return {"tamano": str(len(datos)), "sha256": hashlib.sha256(datos).hexdigest(), "conserje_id": str(conserje_id)}
