"""Tokens aleatorios, hash de tokens y doble factor TOTP.

* Los tokens de sesión, anti-CSRF y de enlaces de un solo uso se guardan
  solo como HMAC-SHA256; el valor real viaja una sola vez al cliente.
* El secreto TOTP se guarda cifrado (ECS-08) con Fernet.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken

from ..config import config

EMISOR_TOTP = "EspacioComún"


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hmac.new(config().clave_secreta.encode(), token.encode(), hashlib.sha256).hexdigest()


def iguales(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def firmar(mensaje: str) -> str:
    return hmac.new(config().clave_secreta.encode(), mensaje.encode(), hashlib.sha256).hexdigest()


# --- Doble factor TOTP de 6 dígitos ------------------------------------
def _fernet() -> Fernet:
    return Fernet(config().clave_cifrado_totp.encode())


def nuevo_secreto_totp() -> str:
    return pyotp.random_base32()


def cifrar_secreto(secreto: str) -> str:
    return _fernet().encrypt(secreto.encode()).decode()


def descifrar_secreto(cifrado: str) -> str | None:
    try:
        return _fernet().decrypt(cifrado.encode()).decode()
    except InvalidToken:
        return None


def verificar_totp(secreto: str, codigo: str) -> bool:
    codigo = (codigo or "").strip().replace(" ", "")
    if len(codigo) != 6 or not codigo.isdigit():
        return False
    return pyotp.TOTP(secreto).verify(codigo, valid_window=1)


def uri_totp(secreto: str, correo: str) -> str:
    return pyotp.TOTP(secreto).provisioning_uri(name=correo, issuer_name=EMISOR_TOTP)


def qr_svg_base64(uri: str) -> str:
    """Código QR en SVG (data URI) para la aplicación autenticadora."""
    buffer = io.BytesIO()
    segno.make(uri, error="m").save(buffer, kind="svg", scale=5, border=2)
    return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode()
