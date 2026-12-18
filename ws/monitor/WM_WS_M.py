import os
import sys
import socket
import ssl
import time
import threading
import requests

carpeta_raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(carpeta_raiz)

from common import tls
from common.protocol.standard_lrc import StandardLRCProtocol
from common.protocol.line_delim import LineDelimitedProtocol


if len(sys.argv) < 4:
    print("Uso: python WM_WS_M.py <puerto_engine> <ip_central:puerto_central> <id_ws> [ubicacion] [protocolo]")
    sys.exit(1)

try:
    puerto = int(sys.argv[1])
    ip_central, puerto_central = sys.argv[2].split(":")
    id_ws = sys.argv[3]
    puerto_central = int(puerto_central)
except ValueError:
    print("El puerto tiene que ser un número")
    sys.exit(1)


ubicacion = None
protocolo_nombre = "lrc"

if len(sys.argv) > 4:
    if sys.argv[4].lower() == "lrc" or sys.argv[4].lower() == "line":
        protocolo_nombre = sys.argv[4].lower()
    else:
        ubicacion = sys.argv[4]

if len(sys.argv) > 5:
    protocolo_nombre = sys.argv[5].lower()

protocolos = {
    "lrc": StandardLRCProtocol,
    "line": LineDelimitedProtocol
}

if protocolo_nombre not in protocolos:
    print(f"Protocolo desconocido: {protocolo_nombre}")
    sys.exit(1)

protocol_class = protocolos[protocolo_nombre]

REGISTRY_URL = os.environ.get("REGISTRY_URL", "https://localhost:5001")
REGISTRY_CERT = os.environ.get("REGISTRY_CERT", os.path.join(carpeta_raiz, "certs", "ca.pem"))
CENTRAL_TLS = tls.tls_activo()
CENTRAL_CA = os.environ.get("CENTRAL_CA", REGISTRY_CERT)
CRED_DIR = os.environ.get("CRED_DIR", ".")
MODO_AUTO = os.environ.get("MODO_AUTO") == "1"
FICHERO_CRED = os.path.join(CRED_DIR, f"credenciales_{id_ws}.txt")

protocol = protocol_class()
lock_central = threading.Lock()

sock_central = None
clave = None
credencial = None
conectado = False
revocada = False
quiere_conexion = False


def pedir_registry(metodo, ruta, **kwargs):
    return requests.request(
        metodo,
        REGISTRY_URL + ruta,
        verify=REGISTRY_CERT,
        timeout=5,
        **kwargs
    )


def cargar_credencial():
    global credencial

    if os.path.exists(FICHERO_CRED):
        with open(FICHERO_CRED) as f:
            credencial = f.read().strip() or None


def registrarse():
    global credencial

    try:
        r = pedir_registry(
            "POST",
            "/registry/stations",
            json={"ws_id": id_ws, "location": ubicacion or "Sin ubicación"}
        )
    except requests.exceptions.RequestException as e:
        print(f"[{id_ws}] WM_Registry no responde.")
        return False

    if r.status_code == 201:
        credencial = r.json()["auth_token"]
        os.makedirs(CRED_DIR, exist_ok=True)

        with open(FICHERO_CRED, "w") as f:
            f.write(credencial)

        os.chmod(FICHERO_CRED, 0o600)  # solo el usuario puede leer el token

        print(f"[{id_ws}] Registro correcto")
        return True

    if r.status_code == 409:
        print(f"[{id_ws}] La estación ya está registrada")
    else:
        print(f"[{id_ws}] Registro denegado: {r.status_code} {r.text.strip()}")

    return False


def darse_de_baja():
    global credencial, conectado, quiere_conexion, clave

    if credencial is None:
        print(f"[{id_ws}] La estación no está registrada")
        return

    try:
        r = pedir_registry(
            "DELETE",
            f"/registry/stations/{id_ws}",
            headers={"Authorization": f"Bearer {credencial}"}
        )
    except requests.exceptions.RequestException as e:
        print(f"[{id_ws}] WM_Registry no responde.")
        return

    if r.status_code == 200:
        if os.path.exists(FICHERO_CRED):
            os.remove(FICHERO_CRED)

        credencial = None
        quiere_conexion = False
        clave = None  # sin registro no hay clave: el Engine la borrará con KEY#
        cerrar_central()
        print(f"[{id_ws}] Baja realizada correctamente")
    else:
        print(f"[{id_ws}] No se ha podido dar de baja: {r.status_code} {r.text.strip()}")


def cerrar_central():
    global sock_central, conectado

    conectado = False

    if sock_central is not None:
        try:
            sock_central.close()
        except OSError:
            pass

        sock_central = None


def autenticarse(silencioso=False):
    global sock_central, clave, conectado, revocada, quiere_conexion

    if credencial is None:
        print(f"[{id_ws}] Primero hay que registrarse")
        return False

    quiere_conexion = True
    peticion = f"AUTH#{id_ws}#{credencial}"

    with lock_central:
        try:
            if sock_central is None:
                crudo = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                nuevo = None
                try:
                    crudo.settimeout(5)
                    crudo.connect((ip_central, puerto_central))
                    if CENTRAL_TLS:
                        ctx = tls.crear_contexto_cliente(CENTRAL_CA)
                        nuevo = ctx.wrap_socket(crudo, server_hostname=ip_central)
                    else:
                        nuevo = crudo
                    nuevo.settimeout(None)
                    protocol.init_connection(nuevo)
                    sock_central = nuevo
                except Exception:
                    for s in (nuevo, crudo):
                        if s is not None:
                            try:
                                s.close()
                            except OSError:
                                pass
                    raise

            respuesta = protocol.send_request(sock_central, peticion)

        except (ssl.SSLError, FileNotFoundError) as err:
            if not silencioso:
                print(f"[{id_ws}] Error TLS conectando con WM_Central: {err}")

            cerrar_central()
            return False

        except (ConnectionError, OSError, ValueError):
            if not silencioso:
                print(f"[{id_ws}] Imposible conectar con WM_Central.")

            cerrar_central()
            return False

    if respuesta.startswith("AUTH_OK#"):
        clave = respuesta[len("AUTH_OK#"):]
        revocada = False
        conectado = True
        print(f"[{id_ws}] Autenticación correcta")
        return True

    print(f"[{id_ws}] Autenticación denegada: {respuesta}")

    if respuesta == "AUTH_DENIED#Token caducado":
        print(f"[{id_ws}] El token ha caducado. Vuelve a registrarte (opción 1) para obtener uno nuevo")

    if respuesta == "AUTH_DENIED#Estación ya conectada":
        cerrar_central()

    return False


def enviar_a_central(mensaje):
    global revocada, clave

    if sock_central is None or not conectado:
        raise ConnectionError("No hay conexión con Central")

    with lock_central:
        respuesta = protocol.send_request(sock_central, mensaje)

    if respuesta == "KO#Clave revocada" and not revocada:
        revocada = True
        clave = None
        print(f"[{id_ws}] La clave ha sido revocada. Hay que autenticarse otra vez")

    return respuesta


def avisar_a_central(mensaje):
    try:
        enviar_a_central(mensaje)
    except (ConnectionError, OSError, ValueError):
        print(f"[{id_ws}] No se ha podido enviar el mensaje a Central")


def vigilar_engine():
    protocol_engine = protocol_class()
    fuga_activa = False
    clave_en_engine = None

    while True:
        try:
            print(f"[{id_ws}] Esperando conexión del Engine...")
            conn_engine, addr = servidor_engine.accept()

            clave_en_engine = None
            print(f"[{id_ws}] Engine conectado desde {addr}")

            protocol_engine.accept_connection(conn_engine)

            while True:
                time.sleep(1)

                try:
                    if clave != clave_en_engine:
                        protocol_engine.send_request(conn_engine, f"KEY#{clave or ''}")
                        clave_en_engine = clave

                    estado = protocol_engine.send_request(
                        conn_engine,
                        f"CHECK_HEALTH#{id_ws}"
                    )

                except (ConnectionError, OSError, ValueError):
                    estado = "KO"
                    conn_engine.close()

                if estado == "KO":
                    if not fuga_activa:
                        print(f"[{id_ws}] Fuga detectada en el Engine")
                        avisar_a_central(f"LEAK#{id_ws}")
                        fuga_activa = True

                    if conn_engine.fileno() == -1:
                        break

                elif estado == "OK":
                    if fuga_activa:
                        print(f"[{id_ws}] Avería solucionada")
                        avisar_a_central(f"RECOVERED#{id_ws}")
                        fuga_activa = False

        except Exception:
            time.sleep(1)


def bucle_ping():
    while True:
        time.sleep(5)

        if not quiere_conexion:
            continue

        if not conectado:
            autenticarse(silencioso=True)
            continue

        try:
            enviar_a_central("PING")
        except (ConnectionError, OSError, ValueError):
            print(f"[{id_ws}] Se ha perdido la conexión con Central. Reintentando...")
            cerrar_central()


def menu():
    while True:
        estado = "conectada" if conectado else "sin conectar"

        if revocada:
            estado = "CLAVE REVOCADA"

        print(f"\n--- MONITOR {id_ws} ({estado}) ---")
        print("1) Registrarse en Registry")
        print("2) Autenticarse en Central")
        print("3) Darse de baja")
        print("0) Salir")

        try:
            opcion = input("> ").strip()
        except EOFError:
            print(f"[{id_ws}] No hay consola disponible")

            while True:
                time.sleep(60)

        if opcion == "1":
            registrarse()

        elif opcion == "2":
            autenticarse()

        elif opcion == "3":
            darse_de_baja()

        elif opcion == "0":
            return

        else:
            print("Opción no válida")


def modo_automatico():
    while credencial is None:
        registrarse()

        if credencial is None:
            time.sleep(3)

    while not autenticarse():
        time.sleep(3)

    while True:
        time.sleep(60)


cargar_credencial()

servidor_engine = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
servidor_engine.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
servidor_engine.bind(("0.0.0.0", puerto))
servidor_engine.listen(1)

print(f"[{id_ws}] Servidor escuchando en el puerto {puerto}")

threading.Thread(target=vigilar_engine, daemon=True).start()
threading.Thread(target=bucle_ping, daemon=True).start()

try:
    modo_tls = f"TLS activo, CA: {CENTRAL_CA}" if CENTRAL_TLS else "sin TLS"
    print(f"[{id_ws}] Monitor iniciado ({modo_tls}). Pulsa Ctrl+C para salir")

    if MODO_AUTO:
        modo_automatico()
    else:
        menu()

except KeyboardInterrupt:
    print(f"\n[{id_ws}] Desconectando de Central...")

finally:
    try:
        protocol.close_connection(sock_central)
    except Exception:
        pass

    cerrar_central()
    servidor_engine.close()

    print(f"[{id_ws}] Monitor cerrado.")