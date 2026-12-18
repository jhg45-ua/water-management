import os
import ssl


def tls_activo(valor=None):
    """Indica si el cifrado TLS entre Monitor y Central está activado (por defecto sí)."""
    if valor is None:
        valor = os.environ.get("CENTRAL_TLS", "1")
    return str(valor).strip().lower() not in ("0", "false", "no")


def crear_contexto_servidor(cert_path, key_path):
    """Crea el SSLContext de servidor (TLS 1.2+) para sockets hacia WM_Central."""
    if not os.path.exists(cert_path) or not os.path.exists(key_path):
        raise FileNotFoundError(f"Faltan certificados TLS de servidor: {cert_path} o {key_path}")

    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    contexto.load_cert_chain(certfile=cert_path, keyfile=key_path)
    return contexto


def crear_contexto_cliente(ca_path):
    """Crea el SSLContext de cliente (TLS 1.2+) verificando el certificado del servidor contra la CA."""
    if not os.path.exists(ca_path):
        raise FileNotFoundError(f"Falta el certificado de la CA: {ca_path}")

    contexto = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_path)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    contexto.check_hostname = True
    contexto.verify_mode = ssl.CERT_REQUIRED
    return contexto
