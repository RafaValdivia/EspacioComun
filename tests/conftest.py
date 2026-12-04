"""Configuración común de pytest.

Las pruebas de integración usan una base PostgreSQL 16 real y migrada:
  DATABASE_URL               conexión de la API (rol espaciocomun_app)
  DATABASE_URL_MIGRACIONES   conexión del dueño del esquema (prepara y limpia los datos)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

# Valores de prueba (no son secretos reales)
os.environ.setdefault("CLAVE_SECRETA", "clave-de-pruebas-no-usar-en-produccion")
os.environ.setdefault("CLAVE_CIFRADO_TOTP", "Ttwp9HDY0J8lFm1VVaK3BbeEtJ5d5w6s3uAqPUn9x6Y=")
os.environ.setdefault("TOKEN_TAREAS", "token-tareas-de-prueba")
os.environ.setdefault("COOKIE_SEGURA", "false")       # el cliente de pruebas usa http://testserver
os.environ.setdefault("ORIGENES_PERMITIDOS", "http://testserver")
os.environ.setdefault("URL_PUBLICA", "http://testserver")
os.environ.setdefault("ALMACENAMIENTO", "local")
os.environ.setdefault("ALMACENAMIENTO_DIR", str(RAIZ / ".pytest_objetos"))
