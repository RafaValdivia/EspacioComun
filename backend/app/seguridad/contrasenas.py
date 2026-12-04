"""Política y almacenamiento de contraseñas (tabla 33, ECS-04, RFC 9106).

* Mínimo 12 y máximo 64 caracteres; se aceptan espacios y frases.
* Se rechazan las contraseñas que aparecen en listas de contraseñas filtradas.
* Sin reglas de composición forzadas.
* Hash Argon2id con sal única por usuario (argon2-cffi). Nunca se guarda ni
  se registra la contraseña en texto plano.
"""
from __future__ import annotations

import unicodedata
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from ..errores import ErrorNegocio

MINIMO = 12
MAXIMO = 64

_hasher = PasswordHasher()  # Argon2id con los parámetros recomendados por RFC 9106
# Hash de referencia para igualar el tiempo de respuesta cuando el correo no existe
_HASH_FICTICIO = _hasher.hash("contraseña-ficticia-para-igualar-tiempos")


@lru_cache
def _filtradas() -> frozenset[str]:
    archivo = Path(__file__).with_name("contrasenas_filtradas.txt")
    if not archivo.exists():
        return frozenset()
    return frozenset(l.strip().lower() for l in archivo.read_text(encoding="utf-8").splitlines()
                     if l.strip() and not l.startswith("#"))


def validar_politica(contrasena: str) -> None:
    normalizada = unicodedata.normalize("NFC", contrasena)
    if len(normalizada) < MINIMO:
        raise ErrorNegocio(422, f"La contraseña debe tener al menos {MINIMO} caracteres.", "contrasena_corta")
    if len(normalizada) > MAXIMO:
        raise ErrorNegocio(422, f"La contraseña puede tener como máximo {MAXIMO} caracteres.", "contrasena_larga")
    if normalizada.lower() in _filtradas():
        raise ErrorNegocio(422, "Esa contraseña aparece en listas de contraseñas filtradas. Elige otra.",
                           "contrasena_filtrada")


def hashear(contrasena: str) -> str:
    return _hasher.hash(unicodedata.normalize("NFC", contrasena))


def verificar(hash_guardado: str | None, contrasena: str) -> bool:
    try:
        return _hasher.verify(hash_guardado or _HASH_FICTICIO, unicodedata.normalize("NFC", contrasena)) \
            and hash_guardado is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
