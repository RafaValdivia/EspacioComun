"""Planificador de tareas para el ambiente local (Docker Compose).

En la nube lo reemplaza el planificador del proveedor (Cloud Scheduler), que llama
a los mismos endpoints: recordatorios, inasistencias y lista de espera cada 15
minutos, y limpieza de fotos huérfanas cada noche.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime

API = os.environ.get("API_URL", "http://api:8000/api")
TOKEN = os.environ["TOKEN_TAREAS"]
INTERVALO = int(os.environ.get("INTERVALO_SEGUNDOS", "900"))


def llamar(tarea: str) -> None:
    solicitud = urllib.request.Request(f"{API}/tareas/{tarea}", method="POST",
                                       headers={"X-Token-Tareas": TOKEN})
    try:
        with urllib.request.urlopen(solicitud, timeout=60) as r:  # nosec B310 - URL interna fija
            print(datetime.now().isoformat(timespec="seconds"), tarea, json.loads(r.read()), flush=True)
    except OSError as exc:
        print(datetime.now().isoformat(timespec="seconds"), tarea, "error:", exc, flush=True)


def esperar_api() -> None:
    while True:
        try:
            with urllib.request.urlopen(f"{API}/salud", timeout=5):  # nosec B310 - URL interna fija
                return
        except OSError:
            time.sleep(5)


esperar_api()
ultima_noche = None
while True:
    for tarea in ("inasistencias", "lista-espera", "recordatorios"):
        llamar(tarea)
    ahora = datetime.now()
    if ahora.hour == 3 and ultima_noche != ahora.date():
        llamar("fotos-huerfanas")
        ultima_noche = ahora.date()
    time.sleep(INTERVALO)
