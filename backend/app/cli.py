"""Comandos de operación (no son pantallas de la aplicación).

  python -m app.cli importar-departamentos listado.csv
      Carga el listado de departamentos que entrega la administración (supuesto de
      la sección 3.1.3). CSV con columnas torre;numero.
  python -m app.cli crear-usuario --rol administrador --nombre "..." --correo "..."
      Crea una cuenta del personal (conserje, administrador o comité). La contraseña
      se lee de la variable CONTRASENA o se pide por teclado. El rol lo asigna el
      servidor: nadie puede elegir su rol al registrarse (sección 3.7.1).
  python -m app.cli datos-ejemplo
      Solo desarrollo y pruebas: carga los datos de ejemplo de app/datos_ejemplo.py.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import os
import sys

from .db import ejecutar, fila, transaccion
from .seguridad import contrasenas


def importar_departamentos(ruta: str) -> int:
    with open(ruta, encoding="utf-8-sig", newline="") as f, transaccion() as conn:
        n = 0
        for registro in csv.DictReader(f, delimiter=";"):
            n += ejecutar(conn, """INSERT INTO departamento (torre, numero) VALUES (:t, :n)
                                   ON CONFLICT ON CONSTRAINT departamento_torre_numero_unico DO NOTHING""",
                          t=(registro.get("torre") or "").strip() or None, n=registro["numero"].strip())
    return n


def crear_usuario(rol: str, nombre: str, correo: str, contrasena: str) -> None:
    contrasenas.validar_politica(contrasena)
    with transaccion() as conn:
        u = fila(conn, """INSERT INTO usuario (nombre, correo, rol, estado, hash_contrasena, consentimiento_en)
                          VALUES (:n, :c, :r, 'activo', :h, now()) RETURNING id""",
                 n=nombre, c=correo, r=rol, h=contrasenas.hashear(contrasena))
    print(f"Cuenta creada ({rol}): {u['id'] if u else ''}")
    if rol == "administrador":
        print("El administrador configurará el doble factor en su primer ingreso.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="comando", required=True)
    imp = sub.add_parser("importar-departamentos")
    imp.add_argument("archivo")
    cu = sub.add_parser("crear-usuario")
    cu.add_argument("--rol", required=True, choices=["conserje", "administrador", "comite"])
    cu.add_argument("--nombre", required=True)
    cu.add_argument("--correo", required=True)
    sub.add_parser("datos-ejemplo")
    args = p.parse_args(argv)

    if args.comando == "importar-departamentos":
        print(f"Departamentos agregados: {importar_departamentos(args.archivo)}")
    elif args.comando == "crear-usuario":
        contrasena = os.environ.get("CONTRASENA") or getpass.getpass("Contraseña (12 o más caracteres): ")
        crear_usuario(args.rol, args.nombre, args.correo, contrasena)
    else:
        from .datos_ejemplo import cargar
        cargar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
