"""Acceso a PostgreSQL con SQLAlchemy + psycopg 3.

Todas las consultas usan parámetros enlazados (ECS-02): el texto del usuario
nunca se concatena en el SQL.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from .config import config


@lru_cache
def motor() -> Engine:
    return create_engine(config().database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)


@contextmanager
def transaccion() -> Iterator[Connection]:
    """Abre una transacción; confirma al salir sin errores y la deshace si hay una excepción."""
    with motor().begin() as conn:
        yield conn


def filas(conn: Connection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(f) for f in conn.execute(text(sql), params).mappings().all()]


def fila(conn: Connection, sql: str, **params: Any) -> dict[str, Any] | None:
    r = conn.execute(text(sql), params).mappings().first()
    return dict(r) if r else None


def valor(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar()


def ejecutar(conn: Connection, sql: str, **params: Any) -> int:
    return conn.execute(text(sql), params).rowcount


def error_postgres(exc: DBAPIError) -> tuple[str | None, str | None]:
    """Devuelve (sqlstate, nombre de la restricción) de un error de psycopg."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    return sqlstate, getattr(diag, "constraint_name", None)
