"""Servicio de disponibilidad, reservas, cancelación y lista de espera.

HU01 Ver disponibilidad · HU02 Reservar con confirmación · HU05 Cancelar una reserva
HU06 (reserva presencial) · HU09 Lista de espera cuando se libera un bloque.

La reserva se guarda dentro de una transacción: el servicio valida las reglas y
PostgreSQL impide el solape con la restricción de exclusión reserva_sin_solape y
el cruce con bloqueos con el disparador reserva_sin_bloqueo.
"""
from __future__ import annotations

import threading
import time as reloj
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError

from ..config import config
from ..db import ejecutar, error_postgres, fila, filas, valor
from ..dominio.reglas import Bloque, dia_local, puede_cancelar, semana_de
from ..errores import ErrorNegocio, acceso_denegado, no_encontrado
from ..repositorios import espacios as repo_espacios
from ..repositorios import reservas as repo
from ..seguridad.autorizacion import UsuarioActual
from ..seguridad.tokens import hash_token, nuevo_token
from . import auditoria, correo
from .correo import Correo


def ahora() -> datetime:
    return datetime.now(timezone.utc)


# --- Caché del calendario (mitigación de denegación de servicio, tabla 34) --
class _CacheCalendario:
    """Guarda por 3 segundos los bloques ocupados de un espacio y se invalida en cada cambio.
    Así el bloque cancelado aparece libre en menos de 5 segundos (métrica técnica HU05)."""

    TTL = 3.0

    def __init__(self) -> None:
        self._datos: dict[tuple[Any, ...], tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def obtener(self, clave: tuple[Any, ...]) -> Any | None:
        with self._lock:
            par = self._datos.get(clave)
            if par and reloj.monotonic() - par[0] < self.TTL:
                return par[1]
            return None

    def guardar(self, clave: tuple[Any, ...], valor_: Any) -> None:
        with self._lock:
            self._datos[clave] = (reloj.monotonic(), valor_)

    def invalidar(self, espacio_id: UUID) -> None:
        with self._lock:
            for k in [k for k in self._datos if k[0] == espacio_id]:
                del self._datos[k]


cache = _CacheCalendario()


def _bloque(r: dict[str, Any]) -> Bloque:
    return Bloque(r["inicio"], r["fin"])


def _regla_o_error(conn: Connection, espacio_id: UUID, en: datetime | None = None) -> dict[str, Any]:
    regla = repo_espacios.regla_vigente(conn, espacio_id, en)
    if regla is None:
        raise ErrorNegocio(422, "El espacio aún no tiene reglas de uso configuradas.", "sin_reglas")
    return regla


def _espacio_activo(conn: Connection, espacio_id: UUID) -> dict[str, Any]:
    espacio = repo_espacios.obtener(conn, espacio_id)
    if espacio is None or not espacio["activo"]:
        raise no_encontrado("El espacio")
    return espacio


def regla_publica(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r[k] for k in repo_espacios.CAMPOS_REGLA} | {"vigente_desde": r["vigente_desde"]}


# --- HU01: disponibilidad --------------------------------------------------
def disponibilidad(conn: Connection, usuario: UsuarioActual, espacio_id: UUID,
                   desde: date, hasta: date) -> dict[str, Any]:
    if hasta < desde or (hasta - desde).days > 31:
        raise ErrorNegocio(422, "El rango de fechas debe tener entre 1 y 31 días.", "rango")
    espacio = _espacio_activo(conn, espacio_id)
    regla_fila = _regla_o_error(conn, espacio_id)
    regla = repo_espacios.a_regla(regla_fila)
    zona = config().zona
    inicio_rango, fin_rango = dia_local(desde, zona)[0], dia_local(hasta, zona)[1]

    clave = (espacio_id, inicio_rango, fin_rango)
    base = cache.obtener(clave)
    if base is None:
        base = (repo.ocupados(conn, espacio_id, inicio_rango, fin_rango),
                repo_espacios.bloqueos(conn, espacio_id, inicio_rango, fin_rango))
        cache.guardar(clave, base)
    ocupados, bloqueos = base

    es_residente = usuario.rol == "residente"
    mis_esperas: dict[datetime, str] = {}
    if es_residente:
        for le in filas(conn, """
                SELECT lower(periodo) AS inicio, estado FROM lista_espera
                 WHERE departamento_id = :dep AND espacio_id = :e AND periodo && tstzrange(:d, :h, '[)')""",
                        dep=usuario.departamento_id, e=espacio_id, d=inicio_rango, h=fin_rango):
            mis_esperas[le["inicio"]] = le["estado"]

    momento = ahora()
    dias = []
    semanas: dict[datetime, dict[str, Any]] = {}
    d = desde
    while d <= hasta:
        bloques = []
        for b in regla.bloques_del_dia(d, zona):
            item: dict[str, Any] = {"inicio": b.inicio, "fin": b.fin}
            bloqueo = next((x for x in bloqueos if b.se_solapa(_bloque(x))), None)
            ocupado = next((x for x in ocupados if b.se_solapa(_bloque(x))), None)
            if bloqueo:
                item |= {"estado": "bloqueado", "motivo": bloqueo["motivo"]}
            elif ocupado:
                if es_residente and ocupado["departamento_id"] == usuario.departamento_id:
                    item |= {"estado": "propia", "codigo": ocupado["codigo"], "reserva_id": ocupado["id"]}
                else:
                    # RNF04: a los residentes solo «Reservado», sin nombre ni departamento
                    item["estado"] = "reservado"
                    if usuario.rol in ("conserje", "administrador"):
                        item["departamento"] = ocupado["departamento"]
                    if es_residente:
                        item["lista_espera"] = mis_esperas.get(b.inicio.astimezone(timezone.utc)) \
                            or mis_esperas.get(b.inicio)
            else:
                item["estado"] = regla.estado_anticipacion(b, momento) or "libre"
            bloques.append(item)
        if es_residente:
            ini_sem, fin_sem = semana_de(datetime.combine(d, datetime.min.time(), tzinfo=zona), zona)
            if ini_sem not in semanas:
                semanas[ini_sem] = {"inicio": ini_sem, "usadas": repo.contar_semana(
                    conn, usuario.departamento_id, espacio_id, ini_sem, fin_sem),  # type: ignore[arg-type]
                    "maximo": regla.max_reservas_semana}
        dias.append({"fecha": d, "bloques": bloques})
        d += timedelta(days=1)

    return {"espacio": {k: espacio[k] for k in ("id", "nombre", "tipo", "capacidad", "descripcion", "foto_url")},
            "regla": regla_publica(regla_fila), "dias": dias, "semanas": list(semanas.values())}


def sugerencias(conn: Connection, espacio_id: UUID, desde: datetime, regla: Any, cantidad: int = 4) -> list[dict]:
    """Bloques libres cercanos para sugerir cuando el bloque ya fue tomado (HU02, criterio 2)."""
    zona = config().zona
    momento = ahora()
    dia = desde.astimezone(zona).date()
    resultado: list[dict[str, Any]] = []
    for extra in range(0, 7):
        d = dia + timedelta(days=extra)
        ini, fin = dia_local(d, zona)
        ocupados = [_bloque(x) for x in repo.ocupados(conn, espacio_id, ini, fin)]
        bloqueos = [_bloque(x) for x in repo_espacios.bloqueos(conn, espacio_id, ini, fin)]
        for b in regla.bloques_del_dia(d, zona):
            if regla.estado_anticipacion(b, momento) is None and \
                    not any(b.se_solapa(o) for o in ocupados + bloqueos):
                resultado.append({"inicio": b.inicio, "fin": b.fin})
                if len(resultado) >= cantidad:
                    return resultado
    return resultado


# --- HU02: reservar ----------------------------------------------------------
def _crear(conn: Connection, espacio_id: UUID, departamento_id: UUID, usuario_id: UUID, inicio: datetime,
           creada_por: str, verificar_anticipacion: bool = True) -> dict[str, Any]:
    espacio = _espacio_activo(conn, espacio_id)
    # Serializa las reservas del mismo departamento para aplicar el límite semanal sin carreras
    if not valor(conn, "SELECT 1 FROM departamento WHERE id = :d FOR UPDATE", d=departamento_id):
        raise no_encontrado("El departamento")
    regla_fila = _regla_o_error(conn, espacio_id)
    regla = repo_espacios.a_regla(regla_fila)
    zona = config().zona
    inicio = inicio.astimezone(timezone.utc)
    bloque = Bloque(inicio, inicio + timedelta(minutes=regla.duracion_bloque_min))
    ini_sem, fin_sem = semana_de(bloque.inicio, zona)
    ocupados = [_bloque(x) for x in repo.ocupados(conn, espacio_id, bloque.inicio, bloque.fin)]
    usadas = repo.contar_semana(conn, departamento_id, espacio_id, ini_sem, fin_sem)
    resultado = regla.validar(bloque, ahora(), zona, ocupados, usadas, verificar_anticipacion)
    if not resultado.valida:
        if resultado.regla == "bloque_tomado":
            raise ErrorNegocio(409, "El bloque ya fue tomado por otro vecino. Elige otro bloque libre.",
                               "bloque_tomado", sugerencias=sugerencias(conn, espacio_id, bloque.inicio, regla))
        raise ErrorNegocio(422, resultado.mensaje, resultado.regla or "regla")
    bloqueo = next(iter(repo_espacios.bloqueos(conn, espacio_id, bloque.inicio, bloque.fin)), None)
    if bloqueo:
        raise ErrorNegocio(422, f"El espacio está bloqueado en ese horario: {bloqueo['motivo']}.", "bloqueado")
    try:
        with conn.begin_nested():
            nueva = repo.insertar(conn, espacio_id, departamento_id, usuario_id, bloque.inicio, bloque.fin,
                                  creada_por)
    except DBAPIError as exc:
        sqlstate, restriccion = error_postgres(exc)
        if sqlstate == "23P01":  # exclusion_violation: otra persona confirmó un instante antes
            raise ErrorNegocio(409, "El bloque ya fue tomado por otro vecino. Elige otro bloque libre.",
                               "bloque_tomado",
                               sugerencias=sugerencias(conn, espacio_id, bloque.inicio, regla)) from exc
        if restriccion == "reserva_sin_bloqueo":
            raise ErrorNegocio(422, "El espacio está bloqueado en ese horario.", "bloqueado") from exc
        raise
    cache.invalidar(espacio_id)
    return {"id": nueva["id"], "codigo": nueva["codigo"], "espacio_id": espacio_id, "espacio": espacio["nombre"],
            "inicio": bloque.inicio, "fin": bloque.fin, "estado": "confirmada", "creada_por": creada_por,
            "departamento_id": departamento_id}


def token_cancelacion(conn: Connection, reserva_id: UUID, usuario_id: UUID, vence: datetime) -> str:
    """Enlace de un solo uso, ligado a la reserva, vigente hasta el inicio del bloque y guardado con hash."""
    token = nuevo_token()
    ejecutar(conn, """INSERT INTO token_un_uso (token_hash, tipo, usuario_id, reserva_id, expira_en)
                      VALUES (:h, 'cancelacion', :u, :r, :v)""", h=hash_token(token), u=usuario_id, r=reserva_id,
             v=vence)
    return token


def reservar(conn: Connection, usuario: UsuarioActual, espacio_id: UUID, inicio: datetime,
             departamento_id: UUID | None) -> tuple[dict[str, Any], list[Correo]]:
    if usuario.rol == "residente":
        departamento = usuario.departamento_id
        creada_por = "residente"
    else:  # conserje: reserva presencial a nombre del departamento (HU02 criterio 5, HU06 criterio 4)
        if departamento_id is None:
            raise ErrorNegocio(422, "Elige el departamento a cuyo nombre se hace la reserva.", "departamento")
        departamento = departamento_id
        creada_por = "conserje"
    reserva = _crear(conn, espacio_id, departamento, usuario.id, inicio, creada_por)  # type: ignore[arg-type]
    depto = fila(conn, "SELECT coalesce(torre || '-', '') || numero AS d FROM departamento WHERE id = :d",
                 d=departamento)
    reserva["departamento"] = depto["d"] if depto else ""
    if creada_por == "conserje":
        auditoria.registrar(conn, usuario.id, "crear", "reserva", reserva["id"],
                            {"codigo": reserva["codigo"], "creada_por": "conserje",
                             "departamento": reserva["departamento"]})
        destinatarios = repo.correos_departamento(conn, departamento)  # type: ignore[arg-type]
    else:
        destinatarios = [usuario.correo]
    token = token_cancelacion(conn, reserva["id"], usuario.id, reserva["inicio"])
    return reserva, [correo.reserva_confirmada(destinatarios, reserva["codigo"], reserva["espacio"],
                                               reserva["inicio"], reserva["fin"], token)]


# --- HU05: cancelar --------------------------------------------------------
def _reserva_propia(conn: Connection, usuario: UsuarioActual, reserva_id: UUID) -> dict[str, Any]:
    reserva = repo.obtener(conn, reserva_id, bloquear=True)
    if reserva is None:
        raise no_encontrado("La reserva")
    # Autorización por propietario: la reserva debe ser del departamento (A01, IDOR)
    if reserva["departamento_id"] != usuario.departamento_id:
        raise acceso_denegado()
    return reserva


def plazo_cancelacion(conn: Connection, reserva: dict[str, Any]) -> int:
    """Las reservas confirmadas conservan la regla con que se crearon."""
    regla = repo_espacios.regla_vigente(conn, reserva["espacio_id"], reserva["creada_en"]) \
        or repo_espacios.regla_vigente(conn, reserva["espacio_id"])
    return regla["plazo_cancelacion_horas"] if regla else 24


def cancelar(conn: Connection, usuario: UsuarioActual, reserva_id: UUID) -> tuple[dict[str, Any], list[Correo]]:
    reserva = _reserva_propia(conn, usuario, reserva_id)
    if reserva["estado"] != "confirmada":
        raise ErrorNegocio(409, "Esta reserva ya no está confirmada.", "estado")
    plazo = plazo_cancelacion(conn, reserva)
    if not puede_cancelar(reserva["inicio"], ahora(), plazo):
        raise ErrorNegocio(422, f"Ya pasó el plazo para cancelar: se puede hasta {plazo} horas antes del inicio. "
                                f"Contacta a la administración, que puede liberar el bloque.", "fuera_de_plazo")
    ejecutar(conn, "UPDATE reserva SET estado = 'cancelada', cancelada_en = now() WHERE id = :r", r=reserva_id)
    ejecutar(conn, """UPDATE token_un_uso SET usado_en = now()
                       WHERE reserva_id = :r AND tipo = 'cancelacion' AND usado_en IS NULL""", r=reserva_id)
    cache.invalidar(reserva["espacio_id"])
    correos = [correo.reserva_cancelada([usuario.correo], reserva["codigo"], reserva["espacio"],
                                        reserva["inicio"], reserva["fin"])]
    correos += notificar_lista_espera(conn, reserva["espacio_id"], reserva["inicio"], reserva["fin"])
    reserva["estado"] = "cancelada"
    return reserva, correos


def abrir_enlace_cancelacion(conn: Connection, usuario: UsuarioActual, token: str) -> dict[str, Any]:
    """HU07: el enlace del correo solo abre la pantalla de confirmación; no cancela por sí mismo."""
    t = fila(conn, """
        UPDATE token_un_uso SET usado_en = now()
         WHERE token_hash = :h AND tipo = 'cancelacion' AND usado_en IS NULL AND expira_en > now()
        RETURNING reserva_id""", h=hash_token(token))
    if t is None:
        raise ErrorNegocio(410, "El enlace ya se usó o venció. Revisa tus reservas en «Mis reservas».", "enlace")
    reserva = _reserva_propia(conn, usuario, t["reserva_id"])
    return reserva | {"plazo_cancelacion_horas": plazo_cancelacion(conn, reserva)}


def mis_reservas(conn: Connection, usuario: UsuarioActual) -> list[dict[str, Any]]:
    momento = ahora()
    resultado = []
    for r in repo.del_departamento(conn, usuario.departamento_id):  # type: ignore[arg-type]
        plazo = plazo_cancelacion(conn, r)
        r["plazo_cancelacion_horas"] = plazo
        r["puede_cancelar"] = r["estado"] == "confirmada" and puede_cancelar(r["inicio"], momento, plazo)
        r.pop("usuario_id", None)
        resultado.append(r)
    return resultado


# --- HU09: lista de espera -------------------------------------------------
def anotarse_lista_espera(conn: Connection, usuario: UsuarioActual, espacio_id: UUID,
                          inicio: datetime) -> dict[str, Any]:
    _espacio_activo(conn, espacio_id)
    regla = repo_espacios.a_regla(_regla_o_error(conn, espacio_id))
    inicio = inicio.astimezone(timezone.utc)
    bloque = Bloque(inicio, inicio + timedelta(minutes=regla.duracion_bloque_min))
    if not regla.es_bloque_del_horario(bloque, config().zona):
        raise ErrorNegocio(422, "El bloque no corresponde al horario del espacio.", "horario")
    estado = regla.estado_anticipacion(bloque, ahora())
    if estado:
        raise ErrorNegocio(422, "Ese bloque está fuera del rango de reserva. " + regla.rango_permitido(), estado)
    ocupado = next(iter(repo.ocupados(conn, espacio_id, bloque.inicio, bloque.fin)), None)
    if ocupado is None:
        raise ErrorNegocio(409, "El bloque está libre: puedes reservarlo directamente.", "libre")
    if ocupado["departamento_id"] == usuario.departamento_id:
        raise ErrorNegocio(409, "Este bloque ya es tuyo.", "propia")
    try:
        with conn.begin_nested():
            nueva = fila(conn, """
                INSERT INTO lista_espera (espacio_id, periodo, departamento_id, usuario_id)
                VALUES (:e, tstzrange(:i, :f, '[)'), :d, :u) RETURNING id, creada_en""",
                         e=espacio_id, i=bloque.inicio, f=bloque.fin, d=usuario.departamento_id, u=usuario.id)
    except DBAPIError as exc:
        if error_postgres(exc)[1] == "lista_espera_unica":
            raise ErrorNegocio(409, "Ya estás en la lista de espera de este bloque.", "duplicada") from exc
        raise
    posicion = valor(conn, """SELECT count(*) FROM lista_espera WHERE espacio_id = :e
                               AND periodo = tstzrange(:i, :f, '[)') AND estado = 'en_espera'""",
                     e=espacio_id, i=bloque.inicio, f=bloque.fin)
    cache.invalidar(espacio_id)
    return {"id": nueva["id"], "posicion": posicion, "inicio": bloque.inicio, "fin": bloque.fin}  # type: ignore


def notificar_lista_espera(conn: Connection, espacio_id: UUID, inicio: datetime, fin: datetime) -> list[Correo]:
    """Al liberarse el bloque se avisa a la primera persona de la lista, que tiene 2 horas para confirmar."""
    if inicio <= ahora():
        return []
    if repo.ocupados(conn, espacio_id, inicio, fin) or repo_espacios.bloqueos(conn, espacio_id, inicio, fin):
        return []
    lista = repo.lista_espera_bloque(conn, espacio_id, inicio, fin)
    if any(x["estado"] == "notificada" and x["plazo_hasta"] > ahora() for x in lista):
        return []
    siguiente = next((x for x in lista if x["estado"] == "en_espera"), None)
    if siguiente is None:
        return []
    horas = config().horas_lista_espera
    ejecutar(conn, """UPDATE lista_espera SET estado = 'notificada', notificada_en = now(),
                             plazo_hasta = now() + make_interval(hours => :h) WHERE id = :id""",
             h=horas, id=siguiente["id"])
    espacio = repo_espacios.obtener(conn, espacio_id)
    return [correo.lista_espera_liberado(siguiente["correo"], espacio["nombre"] if espacio else "", inicio, fin,
                                         horas)]


def confirmar_lista_espera(conn: Connection, usuario: UsuarioActual,
                           entrada_id: UUID) -> tuple[dict[str, Any], list[Correo]]:
    entrada = fila(conn, """SELECT id, espacio_id, departamento_id, estado, plazo_hasta,
                                   lower(periodo) AS inicio, upper(periodo) AS fin
                              FROM lista_espera WHERE id = :id FOR UPDATE""", id=entrada_id)
    if entrada is None:
        raise no_encontrado("La solicitud de lista de espera")
    if entrada["departamento_id"] != usuario.departamento_id:
        raise acceso_denegado()
    if entrada["estado"] != "notificada" or entrada["plazo_hasta"] < ahora():
        raise ErrorNegocio(409, "Este bloque aún no se libera para ti o ya venció el plazo de 2 horas.", "plazo")
    # El límite semanal por departamento también se aplica al asignar desde la lista de espera.
    # La anticipación se verificó al anotarse. Si el bloque ya fue tomado, la API marca la
    # solicitud como vencida en otra transacción (marcar_vencida).
    reserva = _crear(conn, entrada["espacio_id"], usuario.departamento_id, usuario.id,  # type: ignore[arg-type]
                     entrada["inicio"], "residente", verificar_anticipacion=False)
    ejecutar(conn, "UPDATE lista_espera SET estado = 'asignada' WHERE id = :id", id=entrada_id)
    token = token_cancelacion(conn, reserva["id"], usuario.id, reserva["inicio"])
    return reserva, [correo.reserva_confirmada([usuario.correo], reserva["codigo"], reserva["espacio"],
                                               reserva["inicio"], reserva["fin"], token)]


def marcar_vencida(conn: Connection, entrada_id: UUID) -> None:
    ejecutar(conn, "UPDATE lista_espera SET estado = 'vencida' WHERE id = :id AND estado = 'notificada'",
             id=entrada_id)


def mi_lista_espera(conn: Connection, usuario: UsuarioActual) -> list[dict[str, Any]]:
    return filas(conn, """
        SELECT le.id, e.nombre AS espacio, lower(le.periodo) AS inicio, upper(le.periodo) AS fin, le.estado,
               le.plazo_hasta,
               (SELECT count(*) FROM lista_espera o WHERE o.espacio_id = le.espacio_id AND o.periodo = le.periodo
                   AND o.estado IN ('en_espera', 'notificada') AND o.creada_en <= le.creada_en) AS posicion
          FROM lista_espera le JOIN espacio e ON e.id = le.espacio_id
         WHERE le.departamento_id = :dep AND upper(le.periodo) > now() - interval '1 day'
         ORDER BY lower(le.periodo)""", dep=usuario.departamento_id)
