import base64
import os
import struct
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Cifrado simétrico: AES-256 (cifrador de bloque, teoría de Seguridad) en modo GCM.
# GCM cifra (confidencialidad) y añade una etiqueta de autenticación (integridad, contra MITM).
# Nonce aleatorio de 12 bytes por mensaje + marca de tiempo (protección contra repetición).

TTL_DEFECTO = 300  # segundos que un mensaje se considera "fresco"


def nueva_clave():
    # Clave AES de 256 bits (32 bytes aleatorios) en base64 URL-safe: la que Central genera para cada WS
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def cifrar(texto, clave):
    nonce = os.urandom(12)
    datos = struct.pack(">Q", int(time.time())) + texto.encode()  # marca de tiempo (8 bytes) + mensaje
    cifrado = AESGCM(base64.urlsafe_b64decode(clave)).encrypt(nonce, datos, None)
    return base64.urlsafe_b64encode(nonce + cifrado).decode()


def descifrar(token, clave, ttl=TTL_DEFECTO):
    # Devuelve el texto, o None si la clave es otra, el token está manipulado o es demasiado antiguo
    try:
        crudo = base64.urlsafe_b64decode(token)
        datos = AESGCM(base64.urlsafe_b64decode(clave)).decrypt(crudo[:12], crudo[12:], None)
        (marca,) = struct.unpack(">Q", datos[:8])
        if ttl is not None and time.time() - marca > ttl:
            return None
        return datos[8:].decode()
    except (InvalidTag, ValueError, TypeError, struct.error):
        return None