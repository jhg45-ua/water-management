import os
import sys
import socket
import time
import threading
import json
import random

from kafka import KafkaConsumer, KafkaProducer

carpeta_raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(carpeta_raiz)

from common import crypto, topics, messages
from common.protocol.standard_lrc import StandardLRCProtocol
from common.protocol.line_delim import LineDelimitedProtocol


regando = False
monitor_ok = False
productor_kafka = None
clave = None

if len(sys.argv) < 3:
    print("Uso: python WM_WS_E.py <ip_kafka:puerto_kafka> <ip_monitor:puerto_monitor> [protocolo]")
    sys.exit(1)

try:
    dir_kafka, puerto_kafka = sys.argv[1].split(":")
    dir_monitor, puerto_monitor = sys.argv[2].split(":")
    puerto_kafka = int(puerto_kafka)
    puerto_monitor = int(puerto_monitor)
except ValueError:
    print("El puerto tiene que ser un número")
    sys.exit(1)


protocolo_nombre = "lrc"

if len(sys.argv) > 3:
    protocolo_nombre = sys.argv[3].lower()

protocolos = {
    "lrc": StandardLRCProtocol,
    "line": LineDelimitedProtocol
}

if protocolo_nombre not in protocolos:
    print(f"Protocolo desconocido: {protocolo_nombre}")
    sys.exit(1)

protocol_class = protocolos[protocolo_nombre]

id_ws = None
averia = False
protocol = protocol_class()


def conectar_monitor():
    global sock_monitor, monitor_ok

    while True:
        try:
            nuevo = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            nuevo.connect((dir_monitor, puerto_monitor))
            protocol.init_connection(nuevo)

            sock_monitor = nuevo
            monitor_ok = True
            return

        except (ConnectionError, OSError):
            nuevo.close()
            time.sleep(1)


print(f"[ENGINE] Conectando al Monitor en {dir_monitor}:{puerto_monitor}...")
conectar_monitor()
print("[ENGINE] Conectado y listo.")


def leer_teclado():
    global averia, regando

    print(f"[{id_ws}] Pulsa 'k' para avería, 'r' para recuperar, 'm [seg]' para regar y 's' para parar.")

    while True:
        try:
            linea = input()

            if "k" in linea.lower():
                averia = True
                print(f"[{id_ws}] Avería activada")

            elif "r" in linea.lower():
                averia = False
                print(f"[{id_ws}] Avería reparada")

            elif "s" in linea.lower():
                if regando:
                    print(f"[{id_ws}] Parando riego...")
                    regando = False

            elif linea.lower().startswith("m"):
                if averia or not monitor_ok:
                    print(f"[{id_ws}] No se puede regar: estación en avería")

                elif regando:
                    print(f"[{id_ws}] Ya hay un riego en curso")

                elif productor_kafka is None:
                    print(f"[{id_ws}] Kafka todavía no está disponible")

                else:
                    partes = linea.split()
                    duracion = 30

                    if len(partes) > 1:
                        try:
                            duracion = int(partes[1])
                        except ValueError:
                            duracion = 30

                    pet = messages.msj_pet("MANUAL", id_ws, duracion)
                    productor_kafka.send(topics.PETICIONES, messages.a_bytes(pet))
                    productor_kafka.flush()

                    print(f"[{id_ws}] Petición de riego enviada ({duracion} s)")

        except EOFError:
            break


def enviar_telemetria(telem):
    if clave is None:
        print(f"[{id_ws}] No hay clave de cifrado")
        return

    sobre = {
        "ws": id_ws,
        "encrypted": True,
        "payload": crypto.cifrar(json.dumps(telem), clave)
    }

    productor_kafka.send(
        topics.TELEMETRIA,
        key=id_ws.encode("utf-8"),
        value=json.dumps(sobre).encode("utf-8")
    )


def abrir_orden(datos):
    try:
        sobre = json.loads(datos)

        if sobre.get("ws") != id_ws or not sobre.get("encrypted") or clave is None:
            return None

        orden = json.loads(crypto.descifrar(sobre["payload"], clave))

        if orden.get("ws") == id_ws:
            return orden

    except (ValueError, TypeError, AttributeError):
        pass

    print(f"[{id_ws}] Mensajes con WM_Central no comprensibles (¿clave de cifrado distinta?)")
    return None


def simular_riego(operario, duracion):
    global regando

    regando = True
    volumen_total = 0.0

    print(f"[{id_ws}] Electroválvula abierta. Regando durante {duracion} s para {operario}...")

    for segundo in range(1, duracion + 1):
        if not regando or averia:
            print(f"[{id_ws}] Riego detenido")
            break

        time.sleep(1)

        caudal = round(random.uniform(10.0, 14.0), 1)
        volumen_total += round(caudal / 60.0, 2)

        telem = messages.msj_telem(
            id_ws,
            operario,
            caudal,
            round(volumen_total, 2),
            final=False
        )

        enviar_telemetria(telem)

        print(f"[{id_ws}] Telemetría ({segundo}/{duracion} s): {caudal} L/min | Total: {round(volumen_total, 2)} L")

    regando = False

    if not averia:
        telem_final = messages.msj_telem(
            id_ws,
            operario,
            0,
            round(volumen_total, 2),
            final=True
        )

        enviar_telemetria(telem_final)
        productor_kafka.flush()

        print(f"[{id_ws}] Riego finalizado. Consumo: {round(volumen_total, 2)} L")

    else:
        print(f"[{id_ws}] Riego interrumpido por una fuga")


def escuchar_kafka():
    global productor_kafka, regando

    servidor_kafka = f"{dir_kafka}:{puerto_kafka}"

    while True:
        try:
            productor_kafka = KafkaProducer(bootstrap_servers=servidor_kafka)

            consumidor = KafkaConsumer(
                topics.ORDENES,
                bootstrap_servers=servidor_kafka,
                group_id=f"engine-{id_ws}",
                auto_offset_reset="latest"
            )

            print(f"[{id_ws}] Conectado a Kafka. Esperando órdenes...")
            break

        except Exception:
            time.sleep(2)

    for msg in consumidor:
        orden = abrir_orden(msg.value)

        if not orden or orden.get("type") != "COMMAND":
            continue

        if orden.get("ws") == id_ws:
            accion = orden.get("action")

            if accion == messages.ACC_INICIAR:
                if averia or not monitor_ok:
                    print(f"[{id_ws}] No se puede iniciar el riego: estación en avería")

                elif regando:
                    print(f"[{id_ws}] Ya hay un riego en curso")

                else:
                    duracion = orden.get("duration", 30)
                    operario = orden.get("operator", "DESCONOCIDO")

                    threading.Thread(
                        target=simular_riego,
                        args=(operario, duracion),
                        daemon=True
                    ).start()

            elif accion == messages.ACC_PARAR:
                if regando:
                    print(f"[{id_ws}] Orden de parada recibida")
                    regando = False

            elif accion == messages.ACC_BLOQUEAR:
                print(f"[{id_ws}] Estación bloqueada")

                if regando:
                    regando = False

            elif accion == messages.ACC_ACTIVAR:
                print(f"[{id_ws}] Estación activada")


try:
    while True:
        try:
            peticion = protocol.receive_request(sock_monitor)

        except (ConnectionError, OSError):
            peticion = None

        if peticion is None:
            print(f"[{id_ws or 'ENGINE'}] Monitor desconectado. Intentando conectar de nuevo...")

            monitor_ok = False
            sock_monitor.close()

            conectar_monitor()

            print(f"[{id_ws or 'ENGINE'}] Monitor conectado de nuevo.")
            continue

        if peticion.startswith("KEY#"):
            clave = peticion[4:] or None

            if clave:
                print(f"[{id_ws or 'ENGINE'}] Clave de cifrado recibida")
            else:
                print(f"[{id_ws or 'ENGINE'}] Clave de cifrado eliminada")

            protocol.send_response(sock_monitor, "OK")
            continue

        if peticion.startswith("CHECK_HEALTH"):
            partes = peticion.split("#")

            if len(partes) > 1 and id_ws is None:
                id_ws = partes[1]

                print(f"[{id_ws}] ID recibido del Monitor")

                threading.Thread(
                    target=leer_teclado,
                    daemon=True
                ).start()

                threading.Thread(
                    target=escuchar_kafka,
                    daemon=True
                ).start()

            respuesta = "KO" if averia else "OK"
            protocol.send_response(sock_monitor, respuesta)


except KeyboardInterrupt:
    print(f"\n[{id_ws or 'ENGINE'}] Deteniendo Engine...")

finally:
    try:
        protocol.close_connection(sock_monitor)
    except Exception:
        pass

    sock_monitor.close()
    print(f"[{id_ws or 'ENGINE'}] Engine desconectado.")