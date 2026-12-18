import socket
import ssl
import threading
import time
import os

from common import tls
from common.protocol.standard_lrc import StandardLRCProtocol
from common.protocol.line_delim import LineDelimitedProtocol
from src import state
from src import kafka_handlers
from src import seguridad
from database import db

SEPARATOR = "#"

PROTOCOLS = {
    "lrc": StandardLRCProtocol,
    "line": LineDelimitedProtocol
}

MAX_MON = 50
TIEMPO_ESPERA = 5
TIEMPO_VIDA = int(os.environ.get("TIEMPO_VIDA", 15))  # segundos sin noticias del Monitor = caído (0 = desactivado)
ESPERA_VIDA = TIEMPO_VIDA or None
cupo = threading.BoundedSemaphore(MAX_MON)

_RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_CERT_DEFECTO = os.path.join(_RAIZ, "certs", "cert.pem")
_KEY_DEFECTO = os.path.join(_RAIZ, "certs", "key.pem")


def crear_contexto_tls(cert_path=None, key_path=None):
    cert = cert_path or os.environ.get("CENTRAL_CERT", _CERT_DEFECTO)
    key = key_path or os.environ.get("CENTRAL_KEY", _KEY_DEFECTO)
    return tls.crear_contexto_servidor(cert, key)


def reg(texto):
    print(time.strftime("%H:%M:%S"), texto)


def ini_servidor(puerto, protocol_class=StandardLRCProtocol, usar_tls=None, cert_path=None, key_path=None):
    tls_habilitado = tls.tls_activo() if usar_tls is None else bool(usar_tls)
    ssl_context = None
    if tls_habilitado:
        try:
            ssl_context = crear_contexto_tls(cert_path, key_path)
        except (FileNotFoundError, ssl.SSLError) as err:
            reg(f"[SOCKETS] ERROR TLS: {err} (genera los certificados con ./certs/generar_certificados.sh <IP> o usa CENTRAL_TLS=0)")
            return

    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        servidor.bind(("0.0.0.0", puerto))
    except OSError:
        reg(f"[SOCKETS] No se puede abrir el puerto {puerto} (¿ya está en uso?)")
        return

    servidor.listen()
    if ssl_context is not None:
        reg(f"[SOCKETS] Escuchando Monitores con TLS (TLSv1.2+) en el puerto {puerto}")
    else:
        reg(f"[SOCKETS] Escuchando Monitores en el puerto {puerto} (sin TLS)")

    while True:
        conexion, direccion = servidor.accept()
        ip_cliente = direccion[0]

        if not cupo.acquire(blocking=False):
            reg(f"[SOCKETS] Demasiadas conexiones, se rechaza {direccion}")
            db.reg_auditoria(
                "WM_WS_M", "UNKNOWN", ip_cliente, "CONNECTION_REJECTED", "WARNING",
                f"Conexión rechazada: límite máximo alcanzado ({MAX_MON})",
                {"max_mon": MAX_MON},
            )
            conexion.close()
            continue

        reg(f"[SOCKETS] Nueva conexión desde {direccion}")

        threading.Thread(
            target=atender_mon,
            args=(conexion, protocol_class, ip_cliente, ssl_context),
            daemon=True,
        ).start()


def atender_mon(conexion, protocol_class=StandardLRCProtocol, ip_cliente="unknown", ssl_context=None):
    id_estacion = None
    protocol = protocol_class()

    try:
        if ssl_context is not None:
            conexion.settimeout(TIEMPO_ESPERA)
            conexion = ssl_context.wrap_socket(conexion, server_side=True)

        conexion.settimeout(ESPERA_VIDA)
        protocol.accept_connection(conexion)

        while True:
            peticion = protocol.receive_request(conexion)

            if peticion is None:
                break

            conexion.settimeout(TIEMPO_ESPERA)
            respuesta, id_estacion = proc_pet(peticion, id_estacion, ip_cliente)
            protocol.send_response(conexion, respuesta)
            conexion.settimeout(ESPERA_VIDA)

    except ssl.SSLEOFError as err:
        db.reg_auditoria(
            "WM_WS_M", id_estacion or "UNKNOWN", ip_cliente, "SOCKET_ERROR", "WARNING",
            f"Error o timeout en conexión de {id_estacion or 'cliente'}: {err}",
            {"ws_id": id_estacion, "error": str(err)},
        )

    except ssl.SSLError as err:
        db.reg_auditoria(
            "WM_WS_M", id_estacion or "UNKNOWN", ip_cliente, "TLS_ERROR", "SECURITY",
            f"Fallo en handshake TLS desde {ip_cliente}: {err}",
            {"ws_id": id_estacion, "error": str(err)},
        )
        reg(f"[SOCKETS] Error TLS desde {ip_cliente}: {err}")

    except (ConnectionError, OSError, ValueError) as err:
        db.reg_auditoria(
            "WM_WS_M", id_estacion or "UNKNOWN", ip_cliente, "SOCKET_ERROR", "WARNING",
            f"Error o timeout en conexión de {id_estacion or 'cliente'}: {err}",
            {"ws_id": id_estacion, "error": str(err)},
        )

    finally:
        if id_estacion is not None:
            kafka_handlers.estacion_desconectada(id_estacion)
            db.reg_auditoria(
                "WM_WS_M", id_estacion, ip_cliente, "WS_DISCONNECTED", "WARNING",
                f"{id_estacion} desconectada",
                {"ws_id": id_estacion},
            )
            reg(f"[SOCKETS] {id_estacion} desconectada")

        conexion.close()
        cupo.release()


def proc_pet(texto, id_estacion, ip_cliente="unknown"):
    partes = texto.split(SEPARATOR)
    operacion = partes[0]
    if operacion == "PING":
        if id_estacion is not None and state.obt_clave(id_estacion) is None:
            return "KO#Clave revocada", id_estacion
        return "OK", id_estacion
    if operacion == "AUTH":
        return proc_auth(partes, texto, id_estacion, ip_cliente)

    if id_estacion is None:
        db.reg_auditoria(
            "WM_WS_M", "UNKNOWN", ip_cliente, "UNAUTHENTICATED_CMD", "SECURITY",
            f"Operación '{operacion}' rechazada: cliente no autenticado",
            {"operation": operacion},
        )
        return "KO#No autenticado", id_estacion
    if state.obt_clave(id_estacion) is None:
        db.reg_auditoria(
            "WM_WS_M", id_estacion, ip_cliente, "REVOKED_KEY_USED", "SECURITY",
            f"{id_estacion} envía '{operacion}' con la clave revocada: rechazado",
            {"ws_id": id_estacion, "operation": operacion},
        )
        return "KO#Clave revocada", id_estacion
    if operacion in ("LEAK", "RECOVERED"):
        if len(partes) < 2 or partes[1] != id_estacion:
            db.reg_auditoria(
                "WM_WS_M", id_estacion, ip_cliente, "PROTOCOL_ERROR", "WARNING",
                f"ID incorrecto en {operacion}: recibido {partes[1] if len(partes) > 1 else None}",
                {"operation": operacion, "received_id": partes[1] if len(partes) > 1 else None},
            )
            return "KO#Id incorrecto", id_estacion

        if operacion == "LEAK":
            kafka_handlers.estacion_con_fuga(id_estacion)
            db.reg_auditoria(
                "WM_WS_M", id_estacion, ip_cliente, "LEAK", "ERROR",
                f"Avería en {id_estacion}: fuga detectada",
                {"ws_id": id_estacion},
            )
            reg(f"[SOCKETS] AVERÍA en {id_estacion}: fuga detectada")
        else:
            state.cambiar_si(id_estacion, (state.LEAK,), state.ACTIVE)
            db.reg_auditoria(
                "WM_WS_M", id_estacion, ip_cliente, "RECOVERED", "INFO",
                f"{id_estacion} recuperada de fuga y vuelve a ACTIVE",
                {"ws_id": id_estacion},
            )
            reg(f"[SOCKETS] {id_estacion} recuperada")

        return "OK", id_estacion

    db.reg_auditoria(
        "WM_WS_M", id_estacion, ip_cliente, "UNKNOWN_OPERATION", "WARNING",
        f"Operación desconocida '{operacion}' desde {id_estacion}",
        {"operation": operacion},
    )
    return "KO#Operación desconocida", id_estacion


def proc_auth(partes, texto, id_estacion, ip_cliente):
    if len(partes) < 3 or partes[1] == "" or partes[2] == "":
        db.reg_auditoria(
            "WM_WS_M", "UNKNOWN", ip_cliente, "AUTH_FAIL", "SECURITY",
            "Mensaje AUTH con formato incorrecto",
            {"reason": "bad_format"},
        )
        return "AUTH_DENIED#Mensaje AUTH incorrecto", id_estacion

    nuevo_id = partes[1]
    valido, dato = seguridad.verificar_en_registry(nuevo_id, partes[2])
    if not valido:
        db.reg_auditoria(
            "WM_WS_M", nuevo_id, ip_cliente, "AUTH_FAIL", "SECURITY",
            f"Autenticación rechazada para {nuevo_id}: {dato}",
            {"ws_id": nuevo_id, "reason": dato},
        )
        return f"AUTH_DENIED#{dato}", id_estacion
    if not state.hay_estac(nuevo_id):
        state.alta_estac(nuevo_id, dato)

    if nuevo_id == id_estacion:
        if state.clave_revocada(nuevo_id):
            state.cambiar_si(nuevo_id, (state.OUT_OF_SERVICE,), state.ACTIVE)
    else:
        ok, _ = state.cambiar_si(nuevo_id, (state.DISCONNECTED,), state.ACTIVE)
        if not ok:
            db.reg_auditoria(
                "WM_WS_M", nuevo_id, ip_cliente, "AUTH_FAIL", "SECURITY",
                f"Autenticación rechazada para {nuevo_id}: estación ya conectada",
                {"ws_id": nuevo_id, "reason": "already_connected"},
            )
            return "AUTH_DENIED#Estación ya conectada", id_estacion
    clave = seguridad.nueva_clave_para(nuevo_id)
    state.fij_ip(nuevo_id, ip_cliente)
    db.reg_auditoria(
        "WM_WS_M", nuevo_id, ip_cliente, "AUTH_OK", "SECURITY",
        f"{nuevo_id} autenticada correctamente (clave simétrica nueva entregada)",
        {"ws_id": nuevo_id},
    )
    reg(f"[SOCKETS] {nuevo_id} autenticada")
    return f"AUTH_OK#{clave}", nuevo_id