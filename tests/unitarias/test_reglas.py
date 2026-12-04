"""Pruebas unitarias de las reglas de reserva (tabla 38 del informe de la Unidad 2: PU-01 a PU-10)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.dominio.reglas import Bloque, ReglaEspacio, dia_local, puede_cancelar, semana_de

ZONA = ZoneInfo("America/Santiago")
REGLA = ReglaEspacio(hora_inicio=time(10), hora_fin=time(22), duracion_bloque_min=180, anticipacion_min_horas=24,
                     anticipacion_max_dias=14, max_reservas_semana=2, plazo_cancelacion_horas=24)
AHORA = datetime(2027, 1, 4, 9, 0, tzinfo=ZONA)          # lunes
DIA = date(2027, 1, 8)                                       # viernes de la misma semana


def bloque(dia: date, hora: int, duracion: int = 180) -> Bloque:
    inicio = datetime.combine(dia, time(hora), tzinfo=ZONA)
    return Bloque(inicio, inicio + timedelta(minutes=duracion))


def test_pu01_reserva_valida() -> None:
    assert REGLA.validar(bloque(DIA, 13), AHORA, ZONA, [], 0).valida


def test_pu02_bloque_ocupado_se_rechaza_por_solape() -> None:
    r = REGLA.validar(bloque(DIA, 13), AHORA, ZONA, [bloque(DIA, 13)], 0)
    assert not r.valida and r.regla == "bloque_tomado"


def test_pu03_bloques_contiguos_se_aceptan() -> None:
    assert REGLA.validar(bloque(DIA, 16), AHORA, ZONA, [bloque(DIA, 13), bloque(DIA, 19)], 0).valida


def test_pu04_mismo_horario_en_otro_espacio_se_acepta() -> None:
    # Los ocupados son solo los del mismo espacio: otro espacio no aporta bloques
    assert REGLA.validar(bloque(DIA, 13), AHORA, ZONA, ocupados=[], reservas_semana_departamento=1).valida


def test_pu05_limite_semanal_alcanzado_indica_la_regla() -> None:
    r = REGLA.validar(bloque(DIA, 13), AHORA, ZONA, [], 2)
    assert not r.valida and r.regla == "limite_semanal"
    assert "ya tiene 2 reservas" in r.mensaje and "el máximo es 2" in r.mensaje


def test_pu06_anticipacion_menor_a_la_minima() -> None:
    r = REGLA.validar(bloque(date(2027, 1, 4), 19), AHORA, ZONA, [], 0)
    assert not r.valida and r.regla == "anticipacion_minima"
    assert "Se puede reservar desde 14 días" in r.mensaje


def test_pu07_anticipacion_mayor_a_la_maxima() -> None:
    r = REGLA.validar(bloque(date(2027, 1, 25), 13), AHORA, ZONA, [], 0)
    assert not r.valida and r.regla == "anticipacion_maxima"


def test_pu08_duracion_distinta_a_la_del_bloque() -> None:
    r = REGLA.validar(bloque(DIA, 13, duracion=120), AHORA, ZONA, [], 0)
    assert not r.valida and r.regla == "duracion"


@pytest.mark.parametrize("hora", [8, 21, 11])
def test_pu09_fuera_del_horario_del_espacio(hora: int) -> None:
    r = REGLA.validar(bloque(DIA, hora), AHORA, ZONA, [], 0)
    assert not r.valida and r.regla == "horario"


def test_pu10_cancelacion_dentro_y_fuera_de_plazo() -> None:
    inicio = datetime(2027, 1, 8, 13, tzinfo=ZONA)
    assert puede_cancelar(inicio, inicio - timedelta(hours=30), 24)
    assert puede_cancelar(inicio, inicio - timedelta(hours=24), 24)
    assert not puede_cancelar(inicio, inicio - timedelta(hours=12), 24)


def test_bloques_del_dia_y_estado_de_anticipacion() -> None:
    bloques = REGLA.bloques_del_dia(DIA, ZONA)
    assert [b.inicio.hour for b in bloques] == [10, 13, 16, 19]
    assert REGLA.estado_anticipacion(bloques[0], AHORA) is None
    assert REGLA.estado_anticipacion(bloque(date(2027, 1, 4), 10), AHORA.replace(hour=11)) == "pasado"
    assert REGLA.estado_anticipacion(bloque(date(2027, 1, 30), 10), AHORA) == "anticipacion_maxima"
    assert not REGLA.validar(bloque(date(2027, 1, 4), 19), AHORA, ZONA, [], 0,
                             verificar_anticipacion=False).regla


def test_semana_y_dia_con_cambio_de_horario() -> None:
    ini, fin = semana_de(datetime(2027, 1, 8, 13, tzinfo=ZONA), ZONA)
    assert ini.date() == date(2027, 1, 4) and fin.date() == date(2027, 1, 11)
    # El 3 de abril de 2027 dura 25 horas en Chile: nunca se suman 24 horas
    i, f = dia_local(date(2027, 4, 3), ZONA)
    assert f.astimezone(timezone.utc) - i.astimezone(timezone.utc) == timedelta(hours=25)
