"""Datos de ejemplo SOLO para desarrollo y pruebas (ambiente local y de prueba).

Las contraseñas y el secreto TOTP de abajo son valores de prueba de este proyecto;
nunca se cargan en producción. Los espacios siguen el caso de estudio (cancha
multiuso, azotea con quinchos, sala multiuso y piscina de temporada) con los
nombres del prototipo del informe de la Unidad 2.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone

from .config import config
from .db import ejecutar, fila, filas, transaccion, valor
from .seguridad import contrasenas, tokens

ADMIN_TOTP_SECRETO = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"

USUARIOS = [
    # (rol, nombre, correo, contraseña, torre, número, tipo, estado)
    ("administrador", "Patricia Reyes", "admin@espaciocomun.test", "Admin-Prueba-2026!", None, None, None, "activo"),
    ("conserje", "Juan Pérez", "conserje@espaciocomun.test", "Conserje-Prueba-2026", None, None, None, "activo"),
    ("comite", "Gloria Fuentes", "comite@espaciocomun.test", "Comite-Prueba-2026", None, None, None, "activo"),
    ("residente", "María González", "residente@espaciocomun.test", "Residente-Prueba-2026", "B", "1203",
     "arrendatario", "activo"),
    ("residente", "Luis Muñoz", "residente2@espaciocomun.test", "Residente2-Prueba-2026", "A", "405",
     "propietario", "activo"),
    ("residente", "Ana Pérez", "ana.perez@espaciocomun.test", "Pendiente-Prueba-2026", "A", "304",
     "propietario", "pendiente"),
    ("residente", "Jorge Díaz", "jorge.diaz@espaciocomun.test", "Pendiente-Prueba-2026", "B", "1105",
     "arrendatario", "pendiente"),
    ("residente", "Camila Soto", "camila.soto@espaciocomun.test", "Pendiente-Prueba-2026", "A", "702",
     "arrendatario", "pendiente"),
]

ESPACIOS = [
    # nombre, tipo, capacidad, descripción, regla (inicio, fin, duración, ant. mín h, ant. máx d, máx/sem, plazo h)
    ("Quincho azotea", "quincho", 15, "Parrilla, mesa para 15 personas y vista a la cordillera.",
     ("10:00", "22:00", 180, 24, 14, 2, 24)),
    ("Quincho jardín", "quincho", 12, "Parrilla y mesas en el jardín del primer piso.",
     ("10:00", "22:00", 180, 24, 14, 2, 24)),
    ("Cancha multiuso", "cancha", 20, "Cancha de baby fútbol, básquetbol y vóleibol.",
     ("09:00", "22:00", 60, 24, 14, 3, 24)),
    ("Sala multiuso", "sala", 40, "Sala con mesas, sillas y cocina americana.",
     ("10:00", "22:00", 180, 24, 14, 2, 24)),
    ("Piscina (temporada)", "piscina", 30, "Piscina de temporada; abre en diciembre.",
     ("10:00", "20:00", 120, 24, 7, 3, 24)),
]


def cargar() -> None:
    zona = config().zona
    azar = random.Random(2026)  # nosec B311 - solo datos de ejemplo, sin uso criptográfico
    hoy = datetime.now(zona).date()
    with transaccion() as conn:
        if valor(conn, "SELECT count(*) FROM espacio"):
            print("La base ya tiene datos; no se cargan datos de ejemplo.")
            return
        # Listado de departamentos: torres A y B, pisos 1 a 12, unidades 01 a 05
        for torre in ("A", "B"):
            for piso in range(1, 13):
                for unidad in range(1, 6):
                    ejecutar(conn, "INSERT INTO departamento (torre, numero) VALUES (:t, :n)",
                             t=torre, n=f"{piso}{unidad:02d}")
        deptos = {(f["torre"], f["numero"]): f["id"] for f in filas(conn, "SELECT id, torre, numero FROM departamento")}

        ids: dict[str, object] = {}
        for rol, nombre, correo, clave, torre, numero, tipo, estado in USUARIOS:
            u = fila(conn, """
                INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado, hash_contrasena,
                                     consentimiento_en, totp_secreto_cifrado, totp_activo)
                VALUES (:d, :n, :c, :r, :t, :e, :h, now() - interval '2 hours', :s, :ta) RETURNING id""",
                     d=deptos.get((torre, numero)), n=nombre, c=correo, r=rol, t=tipo, e=estado,
                     h=contrasenas.hashear(clave),
                     s=tokens.cifrar_secreto(ADMIN_TOTP_SECRETO) if rol == "administrador" else None,
                     ta=rol == "administrador")
            ids[correo] = u["id"]  # type: ignore[index]

        vigente = datetime.now(timezone.utc) - timedelta(days=90)
        espacios = []
        for nombre, tipo, cap, desc, r in ESPACIOS:
            e = fila(conn, """INSERT INTO espacio (nombre, tipo, capacidad, descripcion) VALUES (:n, :t, :c, :d)
                              RETURNING id""", n=nombre, t=tipo, c=cap, d=desc)
            ejecutar(conn, """
                INSERT INTO regla_espacio (espacio_id, hora_inicio, hora_fin, duracion_bloque_min,
                    anticipacion_min_horas, anticipacion_max_dias, max_reservas_semana, plazo_cancelacion_horas,
                    vigente_desde)
                VALUES (:e, :hi, :hf, :d, :amin, :amax, :max, :plazo, :v)""",
                     e=e["id"], hi=time.fromisoformat(r[0]), hf=time.fromisoformat(r[1]), d=r[2],  # type: ignore
                     amin=r[3], amax=r[4], max=r[5], plazo=r[6], v=vigente)
            espacios.append((e["id"], r))  # type: ignore[index]

        residente, conserje = ids["residente@espaciocomun.test"], ids["conserje@espaciocomun.test"]
        otros = [d for k, d in deptos.items() if k != ("B", "1203")]

        def bloque(dia: date, r: tuple, indice: int) -> tuple[datetime, datetime]:
            ini = datetime.combine(dia, time.fromisoformat(r[0]), tzinfo=zona) + timedelta(minutes=r[2] * indice)
            return ini, ini + timedelta(minutes=r[2])

        def reservar(espacio_id, dia, r, indice, dep, usuario, estado, creada_por="residente", dano=False):
            ini, fin = bloque(dia, r, indice)
            if valor(conn, """SELECT 1 FROM reserva WHERE espacio_id = :e AND estado IN ('confirmada','usada')
                              AND periodo && tstzrange(:i, :f, '[)')""", e=espacio_id, i=ini, f=fin):
                return
            nueva = fila(conn, """
                INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, estado, creada_por,
                                     creada_en, cancelada_en)
                VALUES (siguiente_codigo_reserva(), :e, :d, :u, tstzrange(:i, :f, '[)'), :s, :cp,
                        :ce, CASE WHEN :s = 'cancelada' THEN CAST(:ce AS timestamptz) + interval '1 day' END)
                RETURNING id""", e=espacio_id, d=dep, u=usuario, i=ini, f=fin, s=estado, cp=creada_por,
                          ce=ini - timedelta(days=3))
            if estado == "usada":
                ejecutar(conn, """INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en, devolucion_en, dano,
                                                            dano_detalle)
                                  VALUES (:r, :c, :i, :f, :dano, :det)""", r=nueva["id"], c=conserje,  # type: ignore
                         i=ini + timedelta(minutes=2), f=fin - timedelta(minutes=5), dano=dano,
                         det="Red del arco sur rota." if dano else None)

        # Historial de los últimos 60 días para los reportes
        for dias_atras in range(60, 0, -1):
            dia = hoy - timedelta(days=dias_atras)
            for espacio_id, r in espacios[:4]:
                for indice in range(len(range(0, (int(r[1][:2]) - int(r[0][:2])) * 60 // r[2]))):
                    if azar.random() < 0.35:
                        estado = azar.choices(["usada", "cancelada", "inasistencia"], [80, 13, 7])[0]
                        reservar(espacio_id, dia, r, indice, azar.choice(otros), residente, estado,
                                 dano=estado == "usada" and azar.random() < 0.02)
        # Agenda de hoy para conserjería y bloques reservados por otros vecinos
        q_azotea, r_q = espacios[0]
        cancha, r_c = espacios[2]
        sala, r_s = espacios[3]
        reservar(q_azotea, hoy, r_q, 1, deptos[("B", "1203")], residente, "confirmada")
        reservar(sala, hoy, r_s, 3, deptos[("A", "405")], ids["residente2@espaciocomun.test"], "confirmada")
        reservar(cancha, hoy, r_c, 11, deptos[("A", "504")], conserje, "confirmada", creada_por="conserje")
        for dias in (2, 3, 5):
            reservar(q_azotea, hoy + timedelta(days=dias), r_q, 2, azar.choice(otros), residente, "confirmada")
        reservar(q_azotea, hoy + timedelta(days=4), r_q, 3, deptos[("B", "1203")], residente, "confirmada")
        reservar(cancha, hoy + timedelta(days=2), r_c, 10, deptos[("B", "1203")], residente, "confirmada")
    print("Datos de ejemplo cargados.")
