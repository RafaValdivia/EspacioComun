"""Servicio de correo transaccional con plantillas (SMTP con TLS, puerto 587).

Los correos se envían en segundo plano, después de confirmar la transacción.
Todos los correos son de texto y recuerdan que EspacioComún nunca pide la
contraseña (mitigación de ingeniería social, tabla 34).
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from ..config import config

logger = logging.getLogger("espaciocomun.correo")

PIE = ("\n\n—\nEspacioComún · Reservas de espacios comunes del condominio.\n"
       "EspacioComún nunca te pedirá tu contraseña por correo ni por teléfono.")

_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


@dataclass(frozen=True)
class Correo:
    para: tuple[str, ...]
    asunto: str
    cuerpo: str


def fecha_larga(instante: datetime) -> str:
    local = instante.astimezone(config().zona)
    return f"{_DIAS[local.weekday()]} {local.day} de {_MESES[local.month - 1]} de {local.year}"


def horario(inicio: datetime, fin: datetime) -> str:
    z = config().zona
    return f"{inicio.astimezone(z):%H:%M} a {fin.astimezone(z):%H:%M}"


def enviar(correos: list[Correo]) -> None:
    """Envía una lista de correos. Un error de envío se registra y no afecta la operación (A10)."""
    c = config()
    for correo in correos:
        if not correo.para:
            continue
        mensaje = EmailMessage()
        mensaje["From"] = c.correo_remitente
        mensaje["To"] = ", ".join(correo.para)
        mensaje["Subject"] = correo.asunto
        mensaje["Date"] = formatdate(localtime=True)
        mensaje["Message-ID"] = make_msgid(domain="espaciocomun.cl")
        mensaje.set_content(correo.cuerpo + PIE)
        try:
            if not c.smtp_host:
                logger.info("Correo (sin SMTP configurado) para %d destinatario(s): %s",
                            len(correo.para), correo.asunto)
                continue
            with smtplib.SMTP(c.smtp_host, c.smtp_puerto, timeout=20) as smtp:
                if c.smtp_tls:
                    smtp.starttls(context=ssl.create_default_context())
                if c.smtp_usuario:
                    smtp.login(c.smtp_usuario, c.smtp_contrasena)
                smtp.send_message(mensaje)
        except (OSError, smtplib.SMTPException):
            logger.exception("No se pudo enviar el correo «%s»", correo.asunto)


# --- Plantillas ---------------------------------------------------------
def cuenta_activada(correo: str, nombre: str) -> Correo:
    return Correo((correo,), "Tu cuenta de EspacioComún está activa",
                  f"Hola {nombre}:\n\nLa administración validó tu departamento y tu cuenta ya está activa. "
                  f"Puedes ingresar en {config().url_publica}/ingresar para ver la disponibilidad y reservar.")


def cuenta_bloqueada(correo: str, nombre: str) -> Correo:
    return Correo((correo,), "Bloqueamos temporalmente tu cuenta",
                  f"Hola {nombre}:\n\nRegistramos 5 intentos fallidos seguidos de ingreso a tu cuenta, por lo que "
                  f"la bloqueamos durante {config().minutos_bloqueo} minutos.\n\nSi no fuiste tú, te recomendamos "
                  f"cambiar tu contraseña desde «Recuperar contraseña» y avisar a la administración.")


def alerta_bloqueo_admin(correos: list[str], cuenta: str) -> Correo:
    return Correo(tuple(correos), "Alerta de seguridad: cuenta bloqueada por intentos fallidos",
                  f"Se bloqueó temporalmente la cuenta {cuenta} tras 5 intentos fallidos de ingreso seguidos.\n"
                  f"Revisa el registro de auditoría en {config().url_publica}/admin/auditoria.")


def recuperar_contrasena(correo: str, nombre: str, token: str) -> Correo:
    return Correo((correo,), "Recupera tu contraseña de EspacioComún",
                  f"Hola {nombre}:\n\nPara crear una nueva contraseña abre este enlace. Es de un solo uso y vence en "
                  f"{config().minutos_enlace_recuperacion} minutos:\n\n{config().url_publica}/restablecer?token={token}"
                  f"\n\nSi no pediste este cambio, ignora este correo.")


def reserva_confirmada(para: list[str], codigo: str, espacio: str, inicio: datetime, fin: datetime,
                       token_cancelacion: str | None) -> Correo:
    enlace = (f"\n\nSi no la usarás, cancélala a tiempo para liberar el espacio:\n"
              f"{config().url_publica}/cancelar?token={token_cancelacion}") if token_cancelacion else ""
    return Correo(tuple(para), f"Reserva confirmada {codigo} · {espacio}",
                  f"Tu reserva quedó confirmada.\n\nCódigo: {codigo}\nEspacio: {espacio}\n"
                  f"Fecha: {fecha_larga(inicio)}\nHorario: {horario(inicio, fin)}{enlace}")


def reserva_cancelada(para: list[str], codigo: str, espacio: str, inicio: datetime, fin: datetime) -> Correo:
    return Correo(tuple(para), f"Reserva cancelada {codigo} · {espacio}",
                  f"Tu reserva {codigo} de {espacio} para el {fecha_larga(inicio)}, de {horario(inicio, fin)}, "
                  f"quedó cancelada y el bloque se liberó para otros vecinos.")


def recordatorio(para: list[str], codigo: str, espacio: str, inicio: datetime, fin: datetime,
                 token_cancelacion: str) -> Correo:
    return Correo(tuple(para), f"Recordatorio: mañana tienes {espacio} reservado",
                  f"Te recordamos tu reserva {codigo}.\n\nEspacio: {espacio}\nFecha: {fecha_larga(inicio)}\n"
                  f"Hora: {horario(inicio, fin)}\n\nSi no la usarás, cancélala aquí:\n"
                  f"{config().url_publica}/cancelar?token={token_cancelacion}")


def cancelada_por_bloqueo(para: list[str], codigo: str, espacio: str, inicio: datetime, fin: datetime,
                          motivo: str) -> Correo:
    return Correo(tuple(para), f"Tu reserva {codigo} fue cancelada por un bloqueo del espacio",
                  f"La administración bloqueó {espacio} el {fecha_larga(inicio)} ({horario(inicio, fin)}).\n"
                  f"Motivo: {motivo}\n\nTu reserva {codigo} quedó cancelada. Puedes elegir otro bloque libre en "
                  f"{config().url_publica}/espacios.")


def dano_registrado(para: list[str], codigo: str, espacio: str, departamento: str, inicio: datetime,
                    detalle: str, con_foto: bool) -> Correo:
    return Correo(tuple(para), f"Daño registrado en {espacio} (reserva {codigo})",
                  f"Conserjería registró un daño al recibir {espacio}.\n\nReserva: {codigo}\n"
                  f"Departamento: {departamento}\nFecha: {fecha_larga(inicio)}\nDetalle: {detalle}\n"
                  f"Foto: {'sí (revísala en la aplicación)' if con_foto else 'no'}\n\n"
                  f"Revisa el daño y define la acción en {config().url_publica}/admin/danos.")


def lista_espera_liberado(correo: str, espacio: str, inicio: datetime, fin: datetime, horas: int) -> Correo:
    return Correo((correo,), f"Se liberó el bloque que esperabas en {espacio}",
                  f"Se liberó el bloque de {espacio} del {fecha_larga(inicio)}, de {horario(inicio, fin)}.\n\n"
                  f"Tienes {horas} horas para confirmarlo en «Mis reservas»: {config().url_publica}/mis-reservas\n"
                  f"Si no lo confirmas a tiempo, se avisará a la siguiente persona de la lista.")


def solicitud_eliminacion(correos: list[str], nombre: str) -> Correo:
    return Correo(tuple(correos), "Solicitud de eliminación de datos personales",
                  f"{nombre} pidió eliminar sus datos personales (Ley 21.719). Para atenderla, desactiva la cuenta "
                  f"en «Validar residentes»: sus reservas futuras se cancelan y su historial se anonimiza.\n"
                  f"{config().url_publica}/admin/validar")
