"""Pruebas de la API: pruebas de impacto (PI01 a PI08 del Anexo C de la Unidad 1), funcionales y de
seguridad (PF y PS del informe de la Unidad 2) y escenarios de aceptación de HU01 a HU09."""
from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pyotp
from PIL import Image

from app.config import config
from app.servicios import reservas as svc_reservas

from .conftest import TOTP_ADMIN, CLAVE, Cliente, dia_futuro, ingresar, inicio, sql


def reservar(c: Cliente, espacio, dia, hora: str, **extra):
    return c.post("/reservas", json={"espacio_id": str(espacio), "inicio": inicio(dia, hora), **extra})


def bloques(c: Cliente, espacio, dia) -> list[dict]:
    r = c.get(f"/espacios/{espacio}/disponibilidad", params={"desde": dia.isoformat()})
    assert r.status_code == 200, r.text
    return r.json()["dias"][0]["bloques"]


# --- HU04: acceso validado y datos protegidos ---------------------------------------
def test_hu04_registro_pendiente_validacion_y_activacion(base, correos) -> None:
    anonimo = Cliente()
    deps = anonimo.get("/auth/departamentos").json()
    assert len(deps) == len(base["deps"])
    datos = {"nombre": "Ana Pérez", "correo": "ana@prueba.test", "departamento_id": deps[5]["id"],
             "tipo_residente": "arrendatario", "contrasena": "una frase larga segura", "acepta_tratamiento_datos": True}
    assert anonimo.post("/auth/registro", json=datos).status_code == 202
    # El mismo mensaje aunque el correo ya exista (no revela cuentas)
    assert anonimo.post("/auth/registro", json=datos).status_code == 202
    r = anonimo.post("/auth/login", json={"correo": "ana@prueba.test", "contrasena": "una frase larga segura"})
    assert r.status_code == 403 and r.json()["codigo"] == "cuenta_pendiente"

    admin = ingresar("admin")
    pendientes = admin.get("/usuarios", params={"estado": "pendiente"}).json()
    assert [p["correo"] for p in pendientes] == ["ana@prueba.test"]
    r = admin.patch(f"/usuarios/{pendientes[0]['id']}/validar", json={"aprobar": True})
    assert r.status_code == 200, r.text
    assert any("está activa" in c.asunto for c in correos)
    r = anonimo.post("/auth/login", json={"correo": "ANA@prueba.test", "contrasena": "una frase larga segura"})
    assert r.status_code == 200
    auditoria = admin.get("/auditoria", params={"entidad": "usuario"}).json()
    assert any(a["accion"] == "validar" and a["detalle"] == {"estado": ["pendiente", "activo"]} for a in auditoria)


def test_hu04_rechazo_anonimiza_la_solicitud(base) -> None:
    anonimo = Cliente()
    datos = {"nombre": "Camila Soto", "correo": "camila@prueba.test", "departamento_id": str(base["deps"]["150"]),
             "tipo_residente": "arrendatario", "contrasena": "otra frase larga segura", "acepta_tratamiento_datos": True}
    anonimo.post("/auth/registro", json=datos)
    admin = ingresar("admin")
    uid = admin.get("/usuarios").json()[0]["id"]
    assert admin.patch(f"/usuarios/{uid}/validar", json={"aprobar": False}).status_code == 200
    fila = sql("SELECT nombre, correo, estado FROM usuario WHERE id = :id", id=uid)[0]
    assert fila["estado"] == "bloqueado" and fila["nombre"] == "Cuenta eliminada"
    assert admin.patch(f"/usuarios/{uid}/validar", json={"aprobar": True}).status_code == 409  # ya revisada


def test_pi13_nadie_elige_su_rol_al_registrarse(base) -> None:
    """Informe de Diagnóstico v2, PI13 y sección 3.5.5: el rol lo asigna el servidor."""
    anonimo = Cliente()
    datos = {"nombre": "Intruso", "correo": "intruso@prueba.test", "departamento_id": str(base["deps"]["130"]),
             "tipo_residente": "propietario", "contrasena": "una frase larga segura", "acepta_tratamiento_datos": True}
    r = anonimo.post("/auth/registro", json=datos | {"rol": "administrador"})
    assert r.status_code == 422
    assert not sql("SELECT 1 FROM usuario WHERE correo = 'intruso@prueba.test'")
    assert anonimo.post("/auth/registro", json=datos).status_code == 202
    fila = sql("SELECT rol, estado FROM usuario WHERE correo = 'intruso@prueba.test'")[0]
    assert fila == {"rol": "residente", "estado": "pendiente"}


def test_pf02_contrasena_corta_o_filtrada_se_rechaza(base) -> None:
    anonimo = Cliente()
    datos = {"nombre": "Corta", "correo": "corta@prueba.test", "departamento_id": str(base["deps"]["120"]),
             "tipo_residente": "propietario", "contrasena": "corta123", "acepta_tratamiento_datos": True}
    r = anonimo.post("/auth/registro", json=datos)
    assert r.status_code == 422 and "12 caracteres" in r.json()["mensaje"]
    r = anonimo.post("/auth/registro", json=datos | {"contrasena": "passwordpassword"})
    assert r.status_code == 422 and r.json()["codigo"] == "contrasena_filtrada"
    r = anonimo.post("/auth/registro", json=datos | {"contrasena": "frase valida larga", "acepta_tratamiento_datos": False})
    assert r.status_code == 422 and r.json()["codigo"] == "consentimiento"


def test_ps05_bloqueo_tras_5_intentos_y_aviso(base, correos) -> None:
    c = Cliente()
    for _ in range(4):
        assert c.post("/auth/login", json={"correo": "residente@prueba.test", "contrasena": "x" * 12}).status_code == 401
    r = c.post("/auth/login", json={"correo": "residente@prueba.test", "contrasena": "x" * 12})
    assert r.status_code == 423
    r = c.post("/auth/login", json={"correo": "residente@prueba.test", "contrasena": CLAVE})
    assert r.status_code == 423 and "minutos" in r.json()["mensaje"]
    asuntos = [m.asunto for m in correos]
    assert "Bloqueamos temporalmente tu cuenta" in asuntos
    assert any("Alerta de seguridad" in a for a in asuntos)
    acciones = sql("SELECT accion FROM auditoria WHERE entidad = 'usuario'")
    assert sum(a["accion"] == "ingresar" for a in acciones) == 5 and any(a["accion"] == "bloquear" for a in acciones)


def test_ps06_doble_factor_obligatorio_para_el_administrador(base) -> None:
    c = Cliente()
    r = c.post("/auth/login", json={"correo": "admin@prueba.test", "contrasena": CLAVE})
    assert r.json()["requiere_segundo_factor"] is True
    assert c.get("/usuarios").status_code == 401  # sin el segundo factor no hay acceso
    assert c.post("/auth/segundo-factor", json={"codigo": "000000"}).status_code == 401
    assert c.post("/auth/segundo-factor", json={"codigo": pyotp.TOTP(TOTP_ADMIN).now()}).status_code == 200
    assert c.get("/usuarios").status_code == 200


def test_administrador_sin_doble_factor_debe_configurarlo(base) -> None:
    sql("UPDATE usuario SET totp_activo = false, totp_secreto_cifrado = NULL WHERE rol = 'administrador'")
    c = Cliente()
    r = c.post("/auth/login", json={"correo": "admin@prueba.test", "contrasena": CLAVE})
    assert r.json()["configurar_segundo_factor"] is True
    conf = c.post("/auth/segundo-factor/configuracion").json()
    assert conf["qr"].startswith("data:image/svg+xml;base64,") and conf["uri"].startswith("otpauth://")
    assert c.post("/auth/segundo-factor/activar", json={"codigo": "123456"}).status_code == 401
    r = c.post("/auth/segundo-factor/activar", json={"codigo": pyotp.TOTP(conf["secreto"]).now()})
    assert r.status_code == 200 and c.get("/usuarios").status_code == 200


def test_pi08_endpoint_de_administrador_con_cuenta_de_residente(base) -> None:
    c = ingresar("residente")
    espacio = base["espacios"]["Quincho azotea"]
    regla = {"hora_inicio": "10:00", "hora_fin": "22:00", "duracion_bloque_min": 180, "anticipacion_min_horas": 24,
             "anticipacion_max_dias": 14, "max_reservas_semana": 5, "plazo_cancelacion_horas": 24}
    r = c.put(f"/espacios/{espacio}/reglas", json=regla)
    assert r.status_code == 403 and r.json()["mensaje"] == "Acceso denegado (403)."
    assert sql("SELECT count(*) AS n FROM regla_espacio WHERE espacio_id = :e", e=espacio)[0]["n"] == 1
    comite = ingresar("comite")
    assert comite.get("/usuarios").status_code == 403
    assert comite.get("/espacios").status_code == 403
    assert Cliente().get("/espacios").status_code == 401


def test_ps03_csrf_y_origen(base) -> None:
    c = ingresar("residente")
    espacio = base["espacios"]["Quincho azotea"]
    datos = {"espacio_id": str(espacio), "inicio": inicio(dia_futuro(), "13:00")}
    r = c.http.post("/api/reservas", json=datos)  # sin cabecera X-XSRF-TOKEN
    assert r.status_code == 403 and r.json()["codigo"] == "csrf"
    r = c.post("/reservas", json=datos, headers={"Origin": "https://sitio-externo.example"})
    assert r.status_code == 403 and r.json()["codigo"] == "origen_no_permitido"


def test_sesion_expira_por_inactividad_y_se_invalida_al_salir(base) -> None:
    c = ingresar("residente")
    assert c.get("/usuarios/yo").status_code == 200
    sql("UPDATE sesion SET ultima_actividad = now() - interval '31 minutes'")
    assert c.get("/usuarios/yo").status_code == 401
    c = ingresar("residente")
    assert c.post("/auth/logout").status_code == 200
    assert c.get("/usuarios/yo").status_code == 401


def test_recuperar_contrasena_con_enlace_de_un_solo_uso(base, correos) -> None:
    c = Cliente()
    r1 = c.post("/auth/recuperar", json={"correo": "noexiste@prueba.test"})
    r2 = c.post("/auth/recuperar", json={"correo": "residente@prueba.test"})
    assert r1.json() == r2.json() and len(correos) == 1
    token = correos[0].cuerpo.split("token=")[1].split()[0]
    sesion = ingresar("residente")
    assert c.post("/auth/restablecer", json={"token": token, "contrasena": "nueva frase muy segura"}).status_code == 200
    assert c.post("/auth/restablecer", json={"token": token, "contrasena": "otra frase muy segura"}).status_code == 410
    assert sesion.get("/usuarios/yo").status_code == 401  # las sesiones anteriores se invalidan
    assert c.post("/auth/login", json={"correo": "residente@prueba.test",
                                       "contrasena": "nueva frase muy segura"}).status_code == 200


def test_hu04_mis_datos_corregir_y_pedir_eliminacion(base, correos) -> None:
    c = ingresar("residente")
    yo = c.get("/usuarios/yo").json()
    assert yo["numero"] == "101" and yo["consentimiento_en"]
    r = c.patch("/usuarios/yo", json={"nombre": "María González", "correo": "maria@prueba.test",
                                      "telefono": "+56 9 1234 5678"})
    assert r.status_code == 200 and r.json()["nombre"] == "María González"
    assert c.patch("/usuarios/yo", json={"nombre": "X Y", "correo": "admin@prueba.test"}).status_code == 409
    assert c.post("/usuarios/yo/solicitar-eliminacion").status_code == 200
    assert any("eliminación" in m.asunto for m in correos)
    assert c.post("/usuarios/yo/contrasena", json={"actual": CLAVE, "nueva": "corta"}).status_code == 422
    assert c.post("/usuarios/yo/contrasena", json={"actual": CLAVE, "nueva": "frase nueva bien larga"}).status_code == 200
    assert c.get("/usuarios/yo").status_code == 401


# --- HU01 y HU02: disponibilidad y reserva ------------------------------------------
def test_pi01_reserva_y_privacidad_en_el_calendario(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    a = ingresar("residente")
    r = reservar(a, espacio, dia, "13:00")
    assert r.status_code == 201, r.text
    assert r.json()["codigo"].startswith("R-") and r.json()["estado"] == "confirmada"
    assert correos and correos[0].asunto.startswith("Reserva confirmada")
    assert "/cancelar?token=" in correos[0].cuerpo
    propio = next(b for b in bloques(a, espacio, dia) if b["inicio"].startswith(inicio(dia, "13:00")[:16]))
    assert propio["estado"] == "propia"
    ajeno = next(b for b in bloques(ingresar("residente2"), espacio, dia) if b["estado"] == "reservado")
    assert set(ajeno) <= {"inicio", "fin", "estado", "lista_espera"}  # sin nombre ni departamento
    mias = a.get("/reservas/mias").json()
    assert mias[0]["estado"] == "confirmada" and mias[0]["puede_cancelar"] is True


def test_pi02_reservas_simultaneas_del_mismo_bloque(base) -> None:
    espacio = base["espacios"]["Cancha multiuso"]
    dia = dia_futuro(4)
    conserje = ingresar("conserje")
    deps = list(base["deps"].values())[:50]

    def intentar(dep):
        return reservar(conserje, espacio, dia, "18:00", departamento_id=str(dep)).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codigos = list(pool.map(intentar, deps))
    assert codigos.count(201) == 1 and codigos.count(409) == 49
    assert sql("SELECT count(*) AS n FROM reserva WHERE estado = 'confirmada'")[0]["n"] == 1


def test_hu02_bloque_tomado_sugiere_otros_libres(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    assert reservar(ingresar("residente"), espacio, dia, "13:00").status_code == 201
    r = reservar(ingresar("residente2"), espacio, dia, "13:00")
    assert r.status_code == 409 and r.json()["codigo"] == "bloque_tomado" and r.json()["sugerencias"]


def test_pi03_limite_semanal(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    c = ingresar("residente")
    assert reservar(c, espacio, dia, "10:00").status_code == 201
    assert reservar(c, espacio, dia, "13:00").status_code == 201
    r = reservar(c, espacio, dia, "16:00")
    assert r.status_code == 422 and "ya tiene 2 reservas" in r.json()["mensaje"] and "el máximo es 2" in r.json()["mensaje"]
    semana = c.get(f"/espacios/{espacio}/disponibilidad", params={"desde": dia.isoformat()}).json()["semanas"][0]
    assert semana["usadas"] == 2 and semana["maximo"] == 2


def test_hu02_anticipacion_fuera_de_rango_y_horario(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    c = ingresar("residente")
    r = reservar(c, espacio, dia_futuro(0), "19:00")
    assert r.status_code == 422 and r.json()["codigo"] in ("anticipacion_minima",)
    r = reservar(c, espacio, dia_futuro(20), "13:00")
    assert r.status_code == 422 and r.json()["codigo"] == "anticipacion_maxima"
    r = reservar(c, espacio, dia_futuro(), "11:00")
    assert r.status_code == 422 and r.json()["codigo"] == "horario"
    r = c.post("/reservas", json={"espacio_id": str(espacio), "inicio": "2027-01-10T13:00:00"})
    assert r.status_code == 422 and r.json()["codigo"] == "datos_invalidos"


def test_hu02_reserva_presencial_por_conserjeria(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    c = ingresar("conserje")
    assert reservar(c, espacio, dia_futuro(), "13:00").status_code == 422  # falta el departamento
    r = reservar(c, espacio, dia_futuro(), "13:00", departamento_id=str(base["deps"]["101"]))
    assert r.status_code == 201 and r.json()["creada_por"] == "conserje" and r.json()["departamento"] == "A-101"
    fila = sql("SELECT creada_por, usuario_id FROM reserva")[0]
    assert fila["creada_por"] == "conserje" and fila["usuario_id"] == base["usuarios"]["conserje"]
    assert sql("SELECT accion FROM auditoria WHERE entidad = 'reserva'")[0]["accion"] == "crear"
    assert correos[0].para == ("residente@prueba.test",)
    # La conserjería ve el departamento; nunca nombres
    ajeno = next(b for b in bloques(c, espacio, dia_futuro()) if b["estado"] == "reservado")
    assert ajeno["departamento"] == "A-101"


# --- HU03: reglas, bloqueos y auditoría ----------------------------------------------
REGLA = {"hora_inicio": "10:00", "hora_fin": "22:00", "duracion_bloque_min": 180, "anticipacion_min_horas": 24,
         "anticipacion_max_dias": 14, "max_reservas_semana": 1, "plazo_cancelacion_horas": 24}


def test_pi04_cambio_de_regla_no_afecta_reservas_confirmadas(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    residente = ingresar("residente")
    assert reservar(residente, espacio, dia, "10:00").status_code == 201
    admin = ingresar("admin")
    r = admin.put(f"/espacios/{espacio}/reglas", json=REGLA)
    assert r.status_code == 200, r.text
    assert sql("SELECT estado FROM reserva")[0]["estado"] == "confirmada"
    r = reservar(residente, espacio, dia, "13:00")
    assert r.status_code == 422 and r.json()["codigo"] == "limite_semanal"
    assert residente.get(f"/espacios/{espacio}/reglas").json()["max_reservas_semana"] == 1


def test_hu03_dato_invalido_y_reautenticacion(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    admin = ingresar("admin")
    assert admin.put(f"/espacios/{espacio}/reglas", json=REGLA | {"duracion_bloque_min": 0}).status_code == 422
    assert admin.put(f"/espacios/{espacio}/reglas", json=REGLA | {"max_reservas_semana": -1}).status_code == 422
    r = admin.put(f"/espacios/{espacio}/reglas", json=REGLA | {"hora_fin": "09:00"})
    assert r.status_code == 422 and r.json()["codigo"] == "regla_horario"
    sql("UPDATE sesion SET autenticado_en = now() - interval '20 minutes'")
    r = admin.put(f"/espacios/{espacio}/reglas", json=REGLA)
    assert r.status_code == 401 and r.json()["codigo"] == "reautenticacion_requerida"
    assert admin.post("/auth/reautenticar", json={"contrasena": CLAVE, "codigo": "000000"}).status_code == 401
    r = admin.post("/auth/reautenticar", json={"contrasena": CLAVE, "codigo": pyotp.TOTP(TOTP_ADMIN).now()})
    assert r.status_code == 200
    assert admin.put(f"/espacios/{espacio}/reglas", json=REGLA).status_code == 200


def test_pi07_bloqueo_cancela_avisa_y_queda_en_auditoria(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    residente = ingresar("residente")
    codigo = reservar(residente, espacio, dia, "19:00").json()["codigo"]
    admin = ingresar("admin")
    admin.put(f"/espacios/{espacio}/reglas", json=REGLA | {"max_reservas_semana": 2})
    r = admin.post("/bloqueos", json={"espacio_id": str(espacio), "inicio": inicio(dia, "19:00"),
                                      "fin": inicio(dia, "22:00"), "motivo": "Mantención de parrilla"})
    assert r.status_code == 201 and r.json()["reservas_canceladas"] == [codigo]
    assert any("cancelada por un bloqueo" in m.asunto for m in correos)
    bloqueado = next(b for b in bloques(residente, espacio, dia) if b["estado"] == "bloqueado")
    assert bloqueado["motivo"] == "Mantención de parrilla"
    assert reservar(residente, espacio, dia, "19:00").json()["codigo"] == "bloqueado"
    auditoria = admin.get("/auditoria").json()
    acciones = {(a["accion"], a["entidad"]) for a in auditoria}
    assert ("bloquear", "bloqueo") in acciones and ("modificar", "regla_espacio") in acciones
    cambio = next(a for a in auditoria if a["entidad"] == "regla_espacio")
    assert cambio["usuario"] == "Persona admin" and cambio["fecha_hora"]
    # El conserje ve los bloqueos (solo lectura); el administrador los elimina con registro
    conserje = ingresar("conserje")
    lista = conserje.get("/bloqueos").json()
    assert lista and conserje.post("/bloqueos", json={}).status_code == 403
    assert admin.delete(f"/bloqueos/{lista[0]['id']}").status_code == 204
    assert ("eliminar", "bloqueo") in {(a["accion"], a["entidad"]) for a in admin.get("/auditoria").json()}


def test_rf09_configurar_espacios(base) -> None:
    admin = ingresar("admin")
    r = admin.post("/espacios", json={"espacio": {"nombre": "Sala multiuso", "tipo": "sala", "capacidad": 40},
                                      "regla": REGLA})
    assert r.status_code == 201
    nuevo = r.json()["id"]
    r = admin.put(f"/espacios/{nuevo}", json={"nombre": "Sala multiuso", "tipo": "sala", "capacidad": 35,
                                              "foto_url": "http://inseguro"})
    assert r.status_code == 422
    r = admin.put(f"/espacios/{nuevo}", json={"nombre": "Sala multiuso", "tipo": "sala", "capacidad": 35,
                                              "activo": False})
    assert r.status_code == 200 and r.json()["capacidad"] == 35
    assert all(e["nombre"] != "Sala multiuso" for e in ingresar("residente").get("/espacios").json())
    assert admin.post("/espacios", json={"espacio": {"nombre": "Sala multiuso", "tipo": "sala", "capacidad": 4},
                                         "regla": REGLA}).status_code == 409


# --- HU05 y HU07: cancelación, inasistencia y recordatorios ---------------------------
def test_pi05_cancelar_dentro_del_plazo(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    c = ingresar("residente")
    reserva = reservar(c, espacio, dia, "13:00").json()
    r = c.patch(f"/reservas/{reserva['id']}/cancelar")
    assert r.status_code == 200 and r.json()["estado"] == "cancelada"
    assert any(m.asunto.startswith("Reserva cancelada") for m in correos)
    libre = next(b for b in bloques(c, espacio, dia) if b["inicio"].startswith(inicio(dia, "13:00")[:16]))
    assert libre["estado"] == "libre"
    assert c.patch(f"/reservas/{reserva['id']}/cancelar").status_code == 409


def test_pf03_cancelacion_fuera_de_plazo(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    inicio_bloque = datetime.now(timezone.utc) + timedelta(hours=12)
    rid = sql("""INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por, creada_en)
                 VALUES ('R-2026-9001', :e, :d, :u, tstzrange(:i, :f, '[)'), 'residente', now() - interval '2 days')
                 RETURNING id""", e=espacio, d=base["deps"]["101"], u=base["usuarios"]["residente"],
              i=inicio_bloque, f=inicio_bloque + timedelta(hours=3))[0]["id"]
    r = ingresar("residente").patch(f"/reservas/{rid}/cancelar")
    assert r.status_code == 422 and r.json()["codigo"] == "fuera_de_plazo" and "administración" in r.json()["mensaje"]
    assert ingresar("conserje").patch(f"/reservas/{rid}/cancelar").status_code == 403
    assert ingresar("residente2").patch(f"/reservas/{rid}/cancelar").status_code == 403  # PS-04: IDOR
    assert sql("SELECT estado FROM reserva WHERE id = :id", id=rid)[0]["estado"] == "confirmada"


def _insertar(base, horas_hasta_inicio: float, creada_hace_horas: float, codigo: str, estado: str = "confirmada"):
    ini = datetime.now(timezone.utc) + timedelta(hours=horas_hasta_inicio)
    return sql("""INSERT INTO reserva (codigo, espacio_id, departamento_id, usuario_id, periodo, creada_por, creada_en,
                                       estado, cancelada_en)
                  VALUES (:c, :e, :d, :u, tstzrange(:i, :f, '[)'), 'residente', now() - make_interval(hours => :h),
                          :s, CASE WHEN :s = 'cancelada' THEN now() END) RETURNING id""",
               c=codigo, e=base["espacios"]["Quincho azotea"], d=base["deps"]["101"], u=base["usuarios"]["residente"],
               i=ini, f=ini + timedelta(hours=3), h=creada_hace_horas, s=estado)[0]["id"]


def test_hu07_recordatorio_24_horas_antes(base, correos) -> None:
    _insertar(base, 23.9, 72, "R-2026-9101")                      # recibe recordatorio
    _insertar(base, 23.5 + 24 * 2, 72, "R-2026-9102")             # aún no
    _insertar(base, 10, 1, "R-2026-9103")                         # creada con menos de 24 h: solo confirmación
    _insertar(base, 23.7, 72, "R-2026-9104", estado="cancelada")  # cancelada: no se envía
    c = Cliente()
    assert c.post("/tareas/recordatorios").status_code == 403
    r = c.post("/tareas/recordatorios", headers={"X-Token-Tareas": "token-tareas-de-prueba"})
    assert r.json() == {"recordatorios": 1}
    assert "R-2026-9101" in correos[0].cuerpo and "/cancelar?token=" in correos[0].cuerpo
    assert c.post("/tareas/recordatorios", headers={"X-Token-Tareas": "token-tareas-de-prueba"}).json() == \
        {"recordatorios": 0}


def test_hu07_enlace_de_cancelacion_abre_confirmacion_una_vez(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    c = ingresar("residente")
    reserva = reservar(c, espacio, dia_futuro(), "13:00").json()
    token = correos[0].cuerpo.split("token=")[1].split()[0]
    assert ingresar("residente2").post("/reservas/enlace", json={"token": token}).status_code == 403
    r = c.post("/reservas/enlace", json={"token": token})
    assert r.status_code == 200 and r.json()["codigo"] == reserva["codigo"]
    assert c.post("/reservas/enlace", json={"token": token}).status_code == 410
    assert sql("SELECT estado FROM reserva")[0]["estado"] == "confirmada"  # el enlace no cancela por sí mismo


def test_hu05_inasistencia_al_cierre_del_bloque(base) -> None:
    rid = _insertar(base, -4, 72, "R-2026-9201")
    usado = _insertar(base, -8, 72, "R-2026-9202")
    sql("INSERT INTO registro_uso (reserva_id, conserje_id, entrega_en) VALUES (:r, :c, now() - interval '5 hours')",
        r=usado, c=base["usuarios"]["conserje"])
    r = Cliente().post("/tareas/inasistencias", headers={"X-Token-Tareas": "token-tareas-de-prueba"})
    assert r.json() == {"inasistencias": 1}
    assert sql("SELECT estado FROM reserva WHERE id = :id", id=rid)[0]["estado"] == "inasistencia"
    assert ingresar("residente").get("/reservas/mias").json()[0]["estado"] in ("inasistencia", "confirmada")


# --- HU06: conserjería ----------------------------------------------------------------
def _foto(formato: str = "PNG") -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 40)).save(salida, formato)
    return salida.getvalue()


def test_pi06_entrega_devolucion_y_dano_con_foto(base, correos) -> None:
    rid = _insertar(base, -1, 72, "R-2026-9301")
    conserje = ingresar("conserje")
    hoy = datetime.now(config().zona).date().isoformat()
    agenda = conserje.get("/agenda", params={"fecha": hoy}).json()
    assert any(a["codigo"] == "R-2026-9301" and a["departamento"] == "A-101" for a in agenda)
    assert all("nombre" not in a for a in agenda)
    assert conserje.post(f"/reservas/{rid}/devolucion", json={"dano": False}).status_code == 409  # primero entrega
    assert conserje.post(f"/reservas/{rid}/entrega").status_code == 200
    assert conserje.post(f"/reservas/{rid}/entrega").status_code == 409
    r = conserje.post(f"/reservas/{rid}/fotos", files={"foto": ("dano.gif", b"GIF89a....", "image/gif")})
    assert r.status_code == 422
    clave = conserje.post(f"/reservas/{rid}/fotos", files={"foto": ("dano.png", _foto(), "image/png")}).json()["clave"]
    assert clave.startswith(f"danos/{rid}/") and clave.endswith(".png")
    r = conserje.post(f"/reservas/{rid}/devolucion", json={"dano": True, "dano_detalle": "corta", "foto_clave": clave})
    assert r.status_code == 422
    clave = conserje.post(f"/reservas/{rid}/fotos", files={"foto": ("dano.jpg", _foto("JPEG"), "image/jpeg")}).json()["clave"]
    r = conserje.post(f"/reservas/{rid}/devolucion",
                      json={"dano": True, "dano_detalle": "<img src=x onerror=alert(1)> red rota", "foto_clave": clave})
    assert r.status_code == 200, r.text
    assert any("Daño registrado" in m.asunto for m in correos)
    registro = conserje.get(f"/reservas/{rid}/registro").json()
    assert registro["registro"]["dano"] is True and registro["registro"]["conserje"] == "Persona conserje"
    assert sql("SELECT estado FROM reserva WHERE id = :id", id=rid)[0]["estado"] == "usada"
    admin = ingresar("admin")
    url = admin.get(f"/reservas/{rid}/fotos/{clave}").json()["url"]
    imagen = admin.http.get(url)
    assert imagen.status_code == 200 and imagen.headers["content-type"] == "image/jpeg"
    assert admin.http.get(url.replace("firma=", "firma=0")).status_code == 403
    danos = admin.get("/danos").json()
    assert danos[0]["codigo"] == "R-2026-9301" and danos[0]["foto_clave"] == clave
    assert ingresar("residente").get(f"/reservas/{rid}/fotos/{clave}").status_code == 403


# --- HU08: reportes -------------------------------------------------------------------
def test_hu08_reportes_agregados_y_csv(base) -> None:
    _insertar(base, -30, 72, "R-2026-9401", estado="inasistencia")
    _insertar(base, -54, 72, "R-2026-9402", estado="cancelada")
    _insertar(base, -78, 96, "R-2026-9403", estado="usada")
    hoy = datetime.now(timezone.utc).date()
    comite = ingresar("comite")
    params = {"desde": (hoy - timedelta(days=7)).isoformat(), "hasta": hoy.isoformat()}
    r = comite.get("/reportes", params=params)
    assert r.status_code == 200
    datos = r.json()
    assert datos["totales"]["reservas"] == 3 and datos["totales"]["inasistencias"] == 1
    assert datos["totales"]["tasa_inasistencia"] == 33 and "anterior" in datos and datos["demanda"]
    texto = r.text
    assert "residente@prueba.test" not in texto and "Persona" not in texto  # sin datos personales
    csv = comite.get("/reportes/csv", params=params)
    assert csv.status_code == 200 and "Quincho azotea;3;1;1" in csv.text
    sql("UPDATE sesion SET autenticado_en = now() - interval '1 hour'")
    assert comite.get("/reportes/csv", params=params).status_code == 401
    assert ingresar("residente").get("/reportes", params=params).status_code == 403
    assert comite.get("/reportes", params={"desde": hoy.isoformat(), "hasta": "2020-01-01"}).status_code == 422


# --- HU09: lista de espera --------------------------------------------------------------
def test_hu09_lista_de_espera(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    a, b = ingresar("residente"), ingresar("residente2")
    reserva = reservar(a, espacio, dia, "13:00").json()
    assert b.post("/lista-espera", json={"espacio_id": str(espacio), "inicio": inicio(dia, "16:00")}).status_code == 409
    r = b.post("/lista-espera", json={"espacio_id": str(espacio), "inicio": inicio(dia, "13:00")})
    assert r.status_code == 201 and r.json()["posicion"] == 1
    assert b.post("/lista-espera", json={"espacio_id": str(espacio), "inicio": inicio(dia, "13:00")}).status_code == 409
    entrada = b.get("/lista-espera/mias").json()[0]
    assert b.post(f"/lista-espera/{entrada['id']}/confirmar").status_code == 409  # aún no se libera
    correos.clear()
    a.patch(f"/reservas/{reserva['id']}/cancelar")
    assert any("Se liberó el bloque" in m.asunto and m.para == ("residente2@prueba.test",) for m in correos)
    assert b.get("/lista-espera/mias").json()[0]["estado"] == "notificada"
    r = b.post(f"/lista-espera/{entrada['id']}/confirmar")
    assert r.status_code == 201, r.text
    assert b.get("/lista-espera/mias").json()[0]["estado"] == "asignada"


def test_hu09_sin_confirmacion_se_avisa_a_la_siguiente(base, correos) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    dia = dia_futuro()
    tercero = sql("""INSERT INTO usuario (departamento_id, nombre, correo, rol, tipo_residente, estado,
                         hash_contrasena, consentimiento_en)
                     SELECT id, 'Tercero', 'tercero@prueba.test', 'residente', 'propietario', 'activo', :h, now()
                       FROM departamento WHERE numero = '103' RETURNING id""",
                  h=sql("SELECT hash_contrasena FROM usuario LIMIT 1")[0]["hash_contrasena"])
    assert tercero
    a, b, c = ingresar("residente"), ingresar("residente2"), ingresar("tercero")
    reserva = reservar(a, espacio, dia, "13:00").json()
    for quien in (b, c):
        quien.post("/lista-espera", json={"espacio_id": str(espacio), "inicio": inicio(dia, "13:00")})
    a.patch(f"/reservas/{reserva['id']}/cancelar")
    sql("UPDATE lista_espera SET plazo_hasta = now() - interval '1 minute' WHERE estado = 'notificada'")
    correos.clear()
    r = Cliente().post("/tareas/lista-espera", headers={"X-Token-Tareas": "token-tareas-de-prueba"})
    assert r.json() == {"avisos": 1} and correos[0].para == ("tercero@prueba.test",)


# --- Desactivación de cuentas, errores y cabeceras ---------------------------------------
def test_desactivar_cuenta_cancela_futuras_y_anonimiza(base) -> None:
    espacio = base["espacios"]["Quincho azotea"]
    residente = ingresar("residente")
    reservar(residente, espacio, dia_futuro(), "13:00")
    admin = ingresar("admin")
    activos = admin.get("/usuarios", params={"estado": "activo"}).json()
    uid = next(u["id"] for u in activos if u["correo"] == "residente@prueba.test")
    r = admin.patch(f"/usuarios/{uid}/desactivar")
    assert r.status_code == 200 and len(r.json()["reservas_canceladas"]) == 1
    assert residente.get("/usuarios/yo").status_code == 401
    fila = sql("SELECT nombre, correo, telefono FROM usuario WHERE id = :id", id=uid)[0]
    assert fila["nombre"] == "Cuenta eliminada" and fila["correo"].endswith("@anonimo.invalid")


def test_ecs07_error_general_con_codigo_de_seguimiento(base, monkeypatch) -> None:
    c = ingresar("residente")

    def fallar(*_a, **_k):
        raise RuntimeError("detalle interno que no debe verse")

    monkeypatch.setattr(svc_reservas, "mis_reservas", fallar)
    r = c.get("/reservas/mias")
    assert r.status_code == 500 and "Código de seguimiento" in r.json()["mensaje"]
    assert "detalle interno" not in r.text


def test_cabeceras_de_seguridad_y_limite_de_intentos(base) -> None:
    c = Cliente()
    r = c.get("/auth/departamentos")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and "max-age" in r.headers["strict-transport-security"]
    codigos = [c.post("/auth/login", json={"correo": f"n{i}@prueba.test", "contrasena": "x" * 12}).status_code
               for i in range(12)]
    assert codigos[-1] == 429


def test_conserje_sesion_hasta_el_cambio_de_turno(base) -> None:
    ingresar("conserje")
    fila = sql("""SELECT s.expira_en > now() AND s.expira_en <= now() + interval '24 hours' AS ok
                    FROM sesion s JOIN usuario u ON u.id = s.usuario_id WHERE u.rol = 'conserje'""")[0]
    assert fila["ok"]
