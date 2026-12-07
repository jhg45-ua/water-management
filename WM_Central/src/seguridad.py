import json
import os

import requests

from common import crypto
from database import db
from src import state

REGISTRY_URL = os.environ.get("REGISTRY_URL", "https://localhost:5001")
REGISTRY_CERT = os.environ.get("REGISTRY_CERT", "../certs/ca.pem")


def verificar_en_registry(ws_id, auth_token):
    # Devuelve (ok, ubicacion_o_motivo). verify=REGISTRY_CERT: solo se confía en la CA que firmó el certificado del Registry.
    try:
        r = requests.post(
            REGISTRY_URL + "/registry/verify",
            json={"ws_id": ws_id, "auth_token": auth_token},
            verify=REGISTRY_CERT,
            timeout=5,
        )
    except requests.exceptions.RequestException as error:
        return False, f"Registry no disponible ({type(error).__name__})"

    if r.status_code == 200 and r.json().get("valid"):
        return True, r.json().get("location", ws_id)

    if r.status_code == 401 and r.json().get("error") == "Token expired":
        return False, "Token caducado"

    return False, "Credenciales no válidas"


def nueva_clave_para(ws_id):
    # Crea la clave de la WS y la deja guardada (sustituye a la anterior si la había)
    clave = crypto.nueva_clave()
    state.fij_clave(ws_id, clave)
    return clave


def cifrar_sobre(ws_id, mensaje):
    # Devuelve los bytes del sobre cifrado, o None si la WS no tiene clave
    clave = state.obt_clave(ws_id)
    if clave is None:
        return None

    sobre = {"ws": ws_id, "encrypted": True, "payload": crypto.cifrar(json.dumps(mensaje), clave)}
    return json.dumps(sobre).encode("utf-8")


def abrir_sobre(datos):
    # Devuelve (mensaje, motivo_del_fallo). Si todo va bien, motivo es None.
    try:
        sobre = json.loads(datos)
    except (ValueError, TypeError):
        return None, "sobre no es JSON"

    if not isinstance(sobre, dict) or not sobre.get("encrypted") or "ws" not in sobre or "payload" not in sobre:
        return None, "mensaje sin cifrar o sobre incorrecto"

    ws_id = sobre["ws"]
    clave = state.obt_clave(ws_id)
    if clave is None:
        return None, f"{ws_id} sin clave (no autenticada o revocada)"

    texto = crypto.descifrar(sobre["payload"], clave)
    if texto is None:
        return None, f"no se puede descifrar el mensaje de {ws_id} (etiqueta inválida o caducado)"

    try:
        mensaje = json.loads(texto)
    except ValueError:
        return None, "contenido no es JSON"

    # Comprobación del contrato: el ws del sobre (en claro) debe ser el del mensaje descifrado
    if not isinstance(mensaje, dict) or mensaje.get("ws") != ws_id:
        return None, f"el ws del sobre ({ws_id}) no coincide con el del mensaje"

    return mensaje, None