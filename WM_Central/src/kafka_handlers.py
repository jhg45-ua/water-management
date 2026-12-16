import json
import threading
import time

from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import NoBrokersAvailable

from common import messages, topics
from database import db
from src import state, seguridad


OPERARIO_CENTRAL = "CENTRAL"
GRUPO = "wm-central"

productor = None


def iniciar_kafka(servidor):
    threading.Thread(target=_arrancar, args=(servidor,), daemon=True).start()


def _arrancar(servidor):
    global productor

    productor = _con_reintentos(lambda: KafkaProducer(bootstrap_servers=servidor), "productor")

    escuchas = [(topics.PETICIONES, manejar_peticion), (topics.TELEMETRIA, manejar_telemetria)]

    for topic, manejador in escuchas:
        threading.Thread(target=_bucle_consumidor, args=(topic, servidor, manejador), daemon=True).start()

    threading.Thread(target=_publicar_estaciones, daemon=True).start()

    print(f"[KAFKA] Conectado a {servidor}")


def _publicar_estaciones():
    while True:
        lista = {}
        for ws, datos in state.obt_todas().items():
            lista[ws] = {"location": datos["location"], "status": datos["status"]}

        try:
            _enviar(topics.ESTACIONES, "estaciones", messages.msj_estados(lista))
        except Exception as error:
            print(f"[KAFKA] No se pudo publicar el estado de las estaciones: {error}")

        time.sleep(1)


def _con_reintentos(crear, nombre):
    while True:
        try:
            return crear()
        except NoBrokersAvailable:
            print(f"[KAFKA] No hay broker disponible para el {nombre}. Reintentando en 3 s...")
            time.sleep(3)


def _ws_del_sobre(datos):
    try:
        ws = json.loads(datos).get("ws")
        return ws if isinstance(ws, str) and state.hay_estac(ws) else None
    except (ValueError, TypeError, AttributeError):
        return None


def _bucle_consumidor(topic, servidor, manejador):
    consumidor = _con_reintentos(lambda: KafkaConsumer(topic, bootstrap_servers=servidor, group_id=GRUPO, auto_offset_reset="latest"), f"consumidor de {topic}")

    print(f"[KAFKA] Escuchando {topic}")

    for registro in consumidor:
        if topic == topics.TELEMETRIA:
            mensaje, motivo = seguridad.abrir_sobre(registro.value)
            if mensaje is None:
                print(f"[KAFKA] Telemetría rechazada: {motivo}")
                ws_afectada = _ws_del_sobre(registro.value)
                if ws_afectada and state.fij_error_com(ws_afectada, "Mensajes no comprensibles (clave distinta o mensaje alterado)"):
                    print(f"[KAFKA] Imposible conectar con {ws_afectada}. Mensajes no comprensibles.")
                db.reg_auditoria(
                    "CENTRAL", "KAFKA", "kafka", "KAFKA_SECURITY_FAIL", "SECURITY",
                    f"Telemetría descartada: {motivo}",
                    {"topic": topic, "reason": motivo},
                )
                continue
            elif state.fij_error_com(mensaje["ws"], None):
                print(f"[KAFKA] Comunicación con {mensaje['ws']} restablecida")
        else:
            mensaje = messages.de_bytes(registro.value)

        if mensaje is None:
            print(f"[KAFKA] Mensaje no válido en {topic}, se descarta")
            db.reg_auditoria(
                "CENTRAL", "KAFKA", "kafka", "KAFKA_INVALID_MSG", "WARNING",
                f"Mensaje no válido descartado en {topic}",
                {"topic": topic},
            )
            continue

        try:
            manejador(mensaje)
        except Exception as error:
            print(f"[KAFKA] Error al procesar un mensaje de {topic}: {error}")
            db.reg_auditoria(
                "CENTRAL", "KAFKA", "kafka", "KAFKA_ERROR", "ERROR",
                f"Error procesando mensaje en {topic}: {error}",
                {"topic": topic, "error": str(error)},
            )


def _enviar(topic, clave, mensaje):
    if productor is None:
        print("[KAFKA] Error: Kafka no está iniciado")
        return

    productor.send(topic, key=str(clave).encode("utf-8"), value=messages.a_bytes(mensaje))


def notificar(operario, ws, evento, texto, caudal=0, volumen=0, mostrar=True):
    if mostrar:
        print(f"[RIEGO] {operario} / {ws}: {evento} - {texto}")

    mensaje = messages.msj_notif(operario, ws, evento, texto, caudal, volumen)
    _enviar(topics.NOTIF_FO, operario, mensaje)


def ordenar(ws, accion, operario=None, duracion=None):
    if productor is None:
        print("[KAFKA] Error: Kafka no está iniciado")
        return False

    datos = seguridad.cifrar_sobre(ws, messages.msj_orden(ws, accion, operario, duracion))

    if datos is None:
        print(f"[KAFKA] Orden {accion} no enviada a {ws}: no tiene clave (no autenticada o revocada)")
        db.reg_auditoria(
            "CENTRAL", ws, state.obt_ip(ws), "ORDER_NOT_SENT", "SECURITY",
            f"Orden {accion} no enviada a {ws}: sin clave simétrica",
            {"ws_id": ws, "action": accion},
        )
        return False

    productor.send(topics.ORDENES, key=ws.encode("utf-8"), value=datos)
    return True


def manejar_peticion(mensaje):
    if mensaje["type"] != "REQUEST":
        return

    operario = mensaje.get("operator")
    ws = mensaje.get("ws")
    ip_origen = mensaje.get("ip") or "kafka"

    if not operario or not ws:
        print("[KAFKA] Petición sin operario o estación, se descarta")
        db.reg_auditoria(
            "WM_FO", operario or "UNKNOWN", ip_origen, "WATERING_DENIED", "WARNING",
            "Petición de riego incompleta (sin operario o sin WS)",
            {"operator": operario, "ws_id": ws},
        )
        return

    procesar_peticion(operario, ws, mensaje.get("duration"), ip_origen=ip_origen)


def procesar_peticion(operario, ws, duracion, desde_central=False, ip_origen="127.0.0.1"):
    origen = "CENTRAL" if desde_central else "WM_FO"
    notificar(operario, ws, messages.EV_RECIBIDA, f"Central ha recibido la petición de riego en {ws}")

    try:
        duracion = int(duracion)
    except (TypeError, ValueError):
        duracion = 0

    if duracion <= 0:
        _denegar(operario, ws, "Duración de riego no válida", origen, ip_origen, duracion)
        return False

    if not desde_central and not db.hay_oper(operario):
        _denegar(operario, ws, "Operario no registrado", origen, ip_origen, duracion)
        return False

    reservada, motivo = state.res_riego(ws, operario)

    if not reservada:
        _denegar(operario, ws, motivo, origen, ip_origen, duracion)
        return False

    db.reg_auditoria(
        origen, operario, ip_origen, "WATERING_AUTHORIZED", "INFO",
        f"Riego autorizado en {ws} durante {duracion} s",
        {"ws_id": ws, "operator": operario, "duration": duracion},
    )
    notificar(operario, ws, messages.EV_AUTORIZADA, f"Riego autorizado en {ws} durante {duracion} s")
    ordenar(ws, messages.ACC_INICIAR, operario, duracion)

    return True


def _denegar(operario, ws, motivo, origen="WM_FO", ip_origen="kafka", duracion=None):
    db.reg_auditoria(
        origen, operario, ip_origen, "WATERING_DENIED", "WARNING",
        f"Riego denegado en {ws}: {motivo}",
        {"ws_id": ws, "operator": operario, "duration": duracion, "reason": motivo},
    )
    notificar(operario, ws, messages.EV_DENEGADA, f"Riego denegado en {ws}: {motivo}")


def manejar_telemetria(mensaje):
    if mensaje["type"] != "TELEMETRY":
        return

    ws = mensaje.get("ws")
    caudal = mensaje.get("flow", 0)
    volumen = mensaje.get("volume", 0)

    if not ws:
        return

    if mensaje.get("final"):
        resumen = state.fin_riego(ws, volumen)

        if resumen is not None:
            texto = f"Riego terminado en {ws}: {resumen['volume']:.1f} L en {resumen['duration']} s"
            notificar(resumen["operator"], ws, messages.EV_FINAL, texto, 0, resumen["volume"])
            ip_ws = state.obt_ip(ws)
            db.reg_auditoria(
                "WM_WS_E", ws, ip_ws, "WATERING_FINISHED", "INFO", texto,
                {"ws_id": ws, "operator": resumen["operator"], "volume": resumen["volume"], "duration": resumen["duration"]},
            )
            if resumen.get("blocked_by_weather"):
                ordenar(ws, messages.ACC_BLOQUEAR)
                db.reg_auditoria(
                    "CENTRAL", ws, ip_ws, "WEATHER_BLOCK_AFTER_WATERING", "WARNING",
                    f"{ws} pasa a OUT_OF_SERVICE tras finalizar riego",
                    {"ws_id": ws, "new_status": state.OUT_OF_SERVICE},
                )

        return

    if state.act_riego(ws, caudal, volumen):
        texto = f"Regando en {ws}: {caudal} L/min, {volumen} L"
        notificar(mensaje.get("operator"), ws, messages.EV_PROGRESO, texto, caudal, volumen, mostrar=False)


def estacion_con_fuga(ws):
    _, resumen = state.cambiar_si(ws, (state.ACTIVE, state.WATERING), state.LEAK)

    if resumen is not None:
        ordenar(ws, messages.ACC_PARAR)
        texto = f"Riego cortado en {ws} por una fuga: {resumen['volume']:.1f} L en {resumen['duration']} s"
        notificar(resumen["operator"], ws, messages.EV_FUGA, texto, 0, resumen["volume"])
        db.reg_auditoria(
            "CENTRAL", ws, state.obt_ip(ws), "WATERING_STOPPED_LEAK", "ERROR", texto,
            {"ws_id": ws, "operator": resumen["operator"], "volume": resumen["volume"], "duration": resumen["duration"]},
        )


def estacion_desconectada(ws):
    resumen = state.fij_estado(ws, state.DISCONNECTED)

    if resumen is not None:
        ordenar(ws, messages.ACC_PARAR)
        texto = f"Riego interrumpido en {ws}: la estación se ha desconectado ({resumen['volume']:.1f} L en {resumen['duration']} s)"
        notificar(resumen["operator"], ws, messages.EV_FINAL, texto, 0, resumen["volume"])
        db.reg_auditoria(
            "CENTRAL", ws, state.obt_ip(ws), "WATERING_INTERRUPTED", "WARNING", texto,
            {"ws_id": ws, "operator": resumen["operator"], "volume": resumen["volume"], "duration": resumen["duration"]},
        )


def iniciar_riego_central(ws, duracion):
    return procesar_peticion(OPERARIO_CENTRAL, ws, duracion, desde_central=True, ip_origen="127.0.0.1")


def bloquear_estacion(ws):
    bloqueada, resumen = state.cambiar_si(ws, (state.ACTIVE, state.WATERING), state.OUT_OF_SERVICE)

    if not bloqueada:
        return False

    ordenar(ws, messages.ACC_BLOQUEAR)
    db.reg_auditoria(
        "CENTRAL", ws, state.obt_ip(ws), "WS_BLOCKED", "WARNING",
        f"{ws} bloqueada (OUT_OF_SERVICE)",
        {"ws_id": ws, "new_status": state.OUT_OF_SERVICE},
    )

    if resumen is not None:
        texto = f"Riego cortado en {ws}: la estación ha sido bloqueada por Central ({resumen['volume']:.1f} L en {resumen['duration']} s)"
        notificar(resumen["operator"], ws, messages.EV_FINAL, texto, 0, resumen["volume"])

    return True


def activar_estacion(ws):
    if state.clave_revocada(ws):
        print(f"[ORDEN] {ws} tiene la clave revocada, tiene que autenticarse otra vez")
        return False

    activada, _ = state.cambiar_si(ws, (state.OUT_OF_SERVICE,), state.ACTIVE)

    if activada:
        ordenar(ws, messages.ACC_ACTIVAR)
        db.reg_auditoria(
            "CENTRAL", ws, state.obt_ip(ws), "WS_ACTIVATED", "INFO",
            f"{ws} reactivada (ACTIVE)",
            {"ws_id": ws, "new_status": state.ACTIVE},
        )

    return activada


def revocar_estacion(ws, origen="CENTRAL", actor="ADMIN", ip="127.0.0.1"):
    if state.obt_clave(ws) is None:
        return False

    bloquear_estacion(ws)
    ok = state.revocar_clave(ws)

    if ok:
        db.reg_auditoria(
            origen, actor, ip, "KEY_REVOKED", "SECURITY",
            f"Clave simétrica revocada para {ws}: debe reautenticarse",
            {"ws_id": ws},
        )
    return ok