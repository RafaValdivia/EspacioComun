"""Reglas de reserva, independientes de la base de datos (Informe Unidad 2, sección 3.4.1).

ReglaEspacio.validar() revisa la duración, el horario, la anticipación, el solape
y el límite semanal; puede_cancelar() aplica el plazo de cancelación. Los bloques
y los días se arman en la hora de Chile y nunca sumando 24 horas: el día en que
cambia el horario dura 23 o 25 horas.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Bloque:
    inicio: datetime
    fin: datetime

    def se_solapa(self, otro: "Bloque") -> bool:
        # Rango [inicio, fin): dos bloques contiguos no se solapan
        return self.inicio < otro.fin and otro.inicio < self.fin


@dataclass(frozen=True)
class ResultadoValidacion:
    valida: bool
    regla: str | None = None
    mensaje: str = ""

    @staticmethod
    def ok() -> "ResultadoValidacion":
        return ResultadoValidacion(True)


@dataclass(frozen=True)
class ReglaEspacio:
    hora_inicio: time
    hora_fin: time
    duracion_bloque_min: int
    anticipacion_min_horas: int
    anticipacion_max_dias: int
    max_reservas_semana: int
    plazo_cancelacion_horas: int

    # --- Bloques -------------------------------------------------------
    def bloques_del_dia(self, dia: date, zona: ZoneInfo) -> list[Bloque]:
        bloques: list[Bloque] = []
        duracion = timedelta(minutes=self.duracion_bloque_min)
        inicio_local = datetime.combine(dia, self.hora_inicio)
        fin_dia = datetime.combine(dia, self.hora_fin)
        while inicio_local + duracion <= fin_dia:
            fin_local = inicio_local + duracion
            bloques.append(Bloque(inicio_local.replace(tzinfo=zona), fin_local.replace(tzinfo=zona)))
            inicio_local = fin_local
        return bloques

    def es_bloque_del_horario(self, bloque: Bloque, zona: ZoneInfo) -> bool:
        dia = bloque.inicio.astimezone(zona).date()
        return any(b.inicio == bloque.inicio and b.fin == bloque.fin
                   for b in self.bloques_del_dia(dia, zona))

    # --- Validación ----------------------------------------------------
    def rango_permitido(self) -> str:
        return (f"Se puede reservar desde {self.anticipacion_max_dias} días antes del inicio "
                f"hasta {self.anticipacion_min_horas} horas antes.")

    def validar(self, bloque: Bloque, ahora: datetime, zona: ZoneInfo, ocupados: list[Bloque],
                reservas_semana_departamento: int, verificar_anticipacion: bool = True) -> ResultadoValidacion:
        """Valida una reserva propuesta. `ocupados` son los bloques ya tomados del mismo
        espacio (confirmados o en uso) y `reservas_semana_departamento` las reservas que el
        departamento ya tiene en este espacio en la semana del bloque."""
        if bloque.fin - bloque.inicio != timedelta(minutes=self.duracion_bloque_min):
            return ResultadoValidacion(False, "duracion",
                                       f"La reserva debe durar exactamente un bloque de {self.duracion_bloque_min} minutos.")
        if not self.es_bloque_del_horario(bloque, zona):
            return ResultadoValidacion(False, "horario",
                                       f"El bloque está fuera del horario del espacio "
                                       f"({self.hora_inicio:%H:%M} a {self.hora_fin:%H:%M}).")
        if verificar_anticipacion:
            if bloque.inicio - ahora < timedelta(hours=self.anticipacion_min_horas):
                return ResultadoValidacion(False, "anticipacion_minima",
                                           f"Este espacio se reserva con al menos {self.anticipacion_min_horas} horas "
                                           f"de anticipación. {self.rango_permitido()}")
            if bloque.inicio - ahora > timedelta(days=self.anticipacion_max_dias):
                return ResultadoValidacion(False, "anticipacion_maxima",
                                           f"Este espacio se reserva con hasta {self.anticipacion_max_dias} días "
                                           f"de anticipación. {self.rango_permitido()}")
        if any(bloque.se_solapa(o) for o in ocupados):
            return ResultadoValidacion(False, "bloque_tomado", "El bloque ya fue tomado.")
        if reservas_semana_departamento >= self.max_reservas_semana:
            return ResultadoValidacion(False, "limite_semanal",
                                       f"El departamento ya tiene {reservas_semana_departamento} reservas de este "
                                       f"espacio en esa semana; el máximo es {self.max_reservas_semana}.")
        return ResultadoValidacion.ok()

    def estado_anticipacion(self, bloque: Bloque, ahora: datetime) -> str | None:
        """Devuelve 'pasado', 'anticipacion_minima' o 'anticipacion_maxima' si el bloque aún no se puede reservar."""
        if bloque.inicio <= ahora:
            return "pasado"
        if bloque.inicio - ahora < timedelta(hours=self.anticipacion_min_horas):
            return "anticipacion_minima"
        if bloque.inicio - ahora > timedelta(days=self.anticipacion_max_dias):
            return "anticipacion_maxima"
        return None


def puede_cancelar(inicio: datetime, ahora: datetime, plazo_cancelacion_horas: int) -> bool:
    """Reserva.puedeCancelar(): se cancela solo si faltan al menos `plazo` horas para el inicio."""
    return inicio - ahora >= timedelta(hours=plazo_cancelacion_horas)


def semana_de(instante: datetime, zona: ZoneInfo) -> tuple[datetime, datetime]:
    """Semana de lunes a domingo, en la hora de Chile, que contiene el instante."""
    dia = instante.astimezone(zona).date()
    lunes = dia - timedelta(days=dia.weekday())
    domingo_siguiente = lunes + timedelta(days=7)
    return (datetime.combine(lunes, time(0), tzinfo=zona),
            datetime.combine(domingo_siguiente, time(0), tzinfo=zona))


def dia_local(dia: date, zona: ZoneInfo) -> tuple[datetime, datetime]:
    """Inicio y término de un día en la hora de Chile (puede durar 23, 24 o 25 horas)."""
    return (datetime.combine(dia, time(0), tzinfo=zona),
            datetime.combine(dia + timedelta(days=1), time(0), tzinfo=zona))
