import json
import os
import sys
import tempfile
import types

raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(raiz)
sys.path.append(os.path.join(raiz, "WM_Central"))
try:
    import kafka  # noqa: F401
except ImportError:
    kafka = types.ModuleType("kafka")
    kafka.KafkaProducer = kafka.KafkaConsumer = object
    errors = types.ModuleType("kafka.errors")
    errors.NoBrokersAvailable = Exception
    sys.modules["kafka"] = kafka
    sys.modules["kafka.errors"] = errors

from common import crypto, messages
from database import db
from src import kafka_handlers, seguridad, socket_server, state


def comprobar(condicion, texto):
    if not condicion:
        print("FALLO:", texto)
        sys.exit(1)
    print("ok:", texto)


carpeta = tempfile.mkdtemp()
k1, k2 = crypto.nueva_clave(), crypto.nueva_clave()
comprobar(k1 != k2, "cada clave generada es distinta")
t = crypto.cifrar("hola", k1)
comprobar("#" not in t, "el token AES-GCM no contiene el separador '#'")
comprobar(crypto.descifrar(t, k1) == "hola", "descifrar con la clave correcta")
comprobar(crypto.descifrar(t, k2) is None, "otra clave no descifra")
import base64, struct, time
comprobar(len(base64.urlsafe_b64decode(k1)) == 32, "la clave es AES-256 (32 bytes)")
comprobar(crypto.cifrar("hola", k1) != t, "nonce aleatorio: el mismo texto cifra distinto cada vez")
viejo = crypto.cifrar("hola", k1)
comprobar(crypto.descifrar(viejo, k1, ttl=-1) is None, "un mensaje caducado se rechaza (replay)")
comprobar(crypto.descifrar(t[:-3] + "AAA", k1) is None, "un token manipulado se rechaza (etiqueta GCM)")

# ---------------------------------------------------------------- Registry (contrato 1.1)
sys.argv = ["WM_Registry.py", "5001", os.path.join(carpeta, "registry.db"), carpeta]
sys.path.append(os.path.join(raiz, "WM_Registry"))
import WM_Registry as reg

reg.ini_bd()
web = reg.app.test_client()

r = web.post("/registry/stations", json={"ws_id": "WS-01", "location": "Alicante"})
comprobar(r.status_code == 201 and r.json["auth_token"].startswith("tok_"), "alta devuelve 201 y auth_token")
token = r.json["auth_token"]
comprobar(web.post("/registry/stations", json={"ws_id": "WS-01", "location": "X"}).status_code == 409, "alta repetida -> 409")
comprobar(web.post("/registry/stations", json={"ws_id": "WS-02"}).status_code == 400, "alta sin location -> 400")
comprobar(web.post("/registry/stations", json={"ws_id": "WS 1;--", "location": "X"}).status_code == 400, "ws_id con caracteres raros -> 400")

lista = web.get("/registry/stations").json["stations"]
comprobar(len(lista) == 1 and "auth_token" not in lista[0] and "token_hash" not in lista[0], "la lista no expone tokens")

import sqlite3
guardado = sqlite3.connect(reg.ruta_bd).execute("SELECT token_hash FROM registered_stations").fetchone()[0]
comprobar(token not in guardado and len(guardado) == 64, "en la BD solo hay el hash SHA-256, no el token")

r = web.post("/registry/verify", json={"ws_id": "WS-01", "auth_token": token})
comprobar(r.status_code == 200 and r.json["valid"] is True and "expires_at" in r.json, "verify correcto -> 200")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-01", "auth_token": "tok_mal"}).status_code == 401, "verify con token falso -> 401")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-99", "auth_token": token}).status_code == 401, "verify de WS inexistente -> 401")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-01"}).status_code == 400, "verify sin token -> 400")

comprobar(web.delete("/registry/stations/WS-01").status_code == 401, "baja sin token -> 401")
comprobar(web.delete("/registry/stations/WS-01", headers={"Authorization": "Bearer tok_mal"}).status_code == 401, "baja con token falso -> 401")
comprobar(web.delete("/registry/stations/WS-77", headers={"Authorization": "Bearer " + token}).status_code == 404, "baja de WS inexistente -> 404")
db.ini_bd(os.path.join(carpeta, "wm.db"))
state.cargar_bd()
comprobar(state.obt_clave("WS-01") is None, "WS desconocida: sin clave")
def registry_falso(ws_id, tok):
    r = web.post("/registry/verify", json={"ws_id": ws_id, "auth_token": tok})
    if r.status_code == 200:
        state.fij_token_caduca(ws_id, r.json["expires_at"])
        return True, r.json["location"]
    return False, "Credenciales no válidas"


seguridad.verificar_en_registry = registry_falso

resp, ident = socket_server.proc_pet("AUTH#WS-01#tok_mal", None, "10.0.0.5")
comprobar(resp == "AUTH_DENIED#Credenciales no válidas" and ident is None, "AUTH con token falso -> AUTH_DENIED")
resp, ident = socket_server.proc_pet("AUTH#WS-01", None, "10.0.0.5")
comprobar(resp.startswith("AUTH_DENIED") and ident is None, "AUTH sin token -> AUTH_DENIED")
resp, _ = socket_server.proc_pet("LEAK#WS-01", None, "10.0.0.5")
comprobar(resp == "KO#No autenticado", "LEAK sin autenticar -> KO")

resp, ident = socket_server.proc_pet(f"AUTH#WS-01#{token}", None, "10.0.0.5")
comprobar(resp.startswith("AUTH_OK#") and ident == "WS-01", "AUTH correcto -> AUTH_OK#clave")
clave1 = resp[len("AUTH_OK#"):]
comprobar(state.obt_clave("WS-01") == clave1, "Central guarda la clave de la WS")
comprobar(state.obt_estado("WS-01") == state.ACTIVE, "la WS pasa a ACTIVE")
comprobar(state.obt_estacion_api("WS-01")["key_status"] == "ACTIVE", "key_status = ACTIVE en la API")
comprobar(clave1 not in json.dumps(state.obt_estacion_api("WS-01")), "la API no expone la clave")
comprobar(state.obt_estacion_api("WS-01")["token_expires_at"] is not None, "la API expone la caducidad del token")

resp, _ = socket_server.proc_pet(f"AUTH#WS-01#{token}", None, "10.0.0.6")
comprobar(resp == "AUTH_DENIED#Estación ya conectada", "segunda conexión de la misma WS -> denegada")

acciones = [e["action"] for e in db.list_auditoria(limit=50)]
comprobar("AUTH_OK" in acciones and "AUTH_FAIL" in acciones, "AUTH_OK y AUTH_FAIL quedan en auditoría")
orden = messages.msj_orden("WS-01", messages.ACC_BLOQUEAR)
datos = seguridad.cifrar_sobre("WS-01", orden)
sobre = json.loads(datos)
comprobar(sobre["ws"] == "WS-01" and sobre["encrypted"] is True and "BLOCK" not in sobre["payload"], "sobre {ws, encrypted, payload} sin texto en claro")
comprobar(json.loads(crypto.descifrar(sobre["payload"], clave1)) == orden, "el Engine descifra la orden con su clave")

telem = messages.msj_telem("WS-01", "OP01", 12.0, 3.0)
envio = json.dumps({"ws": "WS-01", "encrypted": True, "payload": crypto.cifrar(json.dumps(telem), clave1)}).encode()
mensaje, motivo = seguridad.abrir_sobre(envio)
comprobar(mensaje == telem and motivo is None, "Central abre la telemetría cifrada")

ajena = json.dumps({"ws": "WS-01", "encrypted": True, "payload": crypto.cifrar(json.dumps(telem), crypto.nueva_clave())}).encode()
comprobar(seguridad.abrir_sobre(ajena)[0] is None, "telemetría cifrada con otra clave -> descartada")
falso_ws = json.dumps({"ws": "WS-01", "encrypted": True, "payload": crypto.cifrar(json.dumps(messages.msj_telem("WS-09", "OP01", 1, 1)), clave1)}).encode()
comprobar(seguridad.abrir_sobre(falso_ws)[0] is None, "ws del sobre distinto del ws del mensaje -> descartada")
comprobar(seguridad.abrir_sobre(messages.a_bytes(telem))[0] is None, "telemetría en claro -> descartada")
comprobar(seguridad.abrir_sobre(b"basura")[0] is None, "datos que no son JSON -> descartados")
class ProductorFalso:
    enviados = []

    def send(self, topic, key=None, value=None):
        self.enviados.append((topic, key, value))


kafka_handlers.productor = ProductorFalso()
comprobar(kafka_handlers.ordenar("WS-01", messages.ACC_ACTIVAR) is True, "con clave, ordenar() publica el sobre")
comprobar(ProductorFalso.enviados[-1][1] == b"WS-01", "la clave del registro de Kafka es el id de la WS")

comprobar(kafka_handlers.revocar_estacion("WS-01") is True, "revocar_estacion -> True")
comprobar(state.obt_clave("WS-01") is None and state.obt_estado("WS-01") == state.OUT_OF_SERVICE, "tras revocar: sin clave y OUT_OF_SERVICE")
comprobar(state.obt_estacion_api("WS-01")["key_status"] == "REVOKED", "key_status = REVOKED")
bloqueo = json.loads(ProductorFalso.enviados[-1][2])
comprobar(crypto.descifrar(bloqueo["payload"], clave1) is not None, "la orden BLOCK se envió con la clave todavía válida")

antes = len(ProductorFalso.enviados)
comprobar(kafka_handlers.ordenar("WS-01", messages.ACC_ACTIVAR) is False and len(ProductorFalso.enviados) == antes, "sin clave no se publica nada")
comprobar(seguridad.abrir_sobre(envio)[0] is None, "la telemetría cifrada con la clave anterior se descarta")
comprobar(kafka_handlers.revocar_estacion("WS-01") is False, "revocar dos veces -> False")

resp, _ = socket_server.proc_pet("PING", "WS-01", "10.0.0.5")
comprobar(resp == "KO#Clave revocada", "PING con clave revocada -> KO#Clave revocada")
resp, _ = socket_server.proc_pet("LEAK#WS-01", "WS-01", "10.0.0.5")
comprobar(resp == "KO#Clave revocada", "LEAK con clave revocada -> KO#Clave revocada")

# Reautenticación en la misma conexión: clave nueva y vuelve a ACTIVE
resp, ident = socket_server.proc_pet(f"AUTH#WS-01#{token}", "WS-01", "10.0.0.5")
clave2 = resp[len("AUTH_OK#"):]
comprobar(resp.startswith("AUTH_OK#") and clave2 != clave1, "reautenticación -> clave NUEVA distinta")
comprobar(state.obt_estado("WS-01") == state.ACTIVE and state.obt_estacion_api("WS-01")["key_status"] == "ACTIVE", "tras reautenticar: ACTIVE")
comprobar(seguridad.abrir_sobre(envio)[0] is None, "la clave vieja sigue sin servir")
resp, _ = socket_server.proc_pet("PING", "WS-01", "10.0.0.5")
comprobar(resp == "OK", "PING vuelve a funcionar")
acciones = [e["action"] for e in db.list_auditoria(limit=100)]
comprobar("KEY_REVOKED" in acciones and "REVOKED_KEY_USED" in acciones and "ORDER_NOT_SENT" in acciones, "revocación y usos indebidos quedan en auditoría")

# Tokens caducables
r = web.post("/registry/stations", json={"ws_id": "WS-EXP", "location": "Elche"})
tok_exp = r.json["auth_token"]
comprobar("expires_at" in r.json, "el alta devuelve expires_at")
con = reg.obt_conex()
con.execute("UPDATE registered_stations SET expires_at = '2000-01-01T00:00:00Z' WHERE ws_id = 'WS-EXP'")
con.commit(); con.close()
r = web.post("/registry/verify", json={"ws_id": "WS-EXP", "auth_token": tok_exp})
comprobar(r.status_code == 401 and r.json.get("error") == "Token expired", "un token caducado se rechaza en verify")
r = web.post("/registry/stations", json={"ws_id": "WS-EXP", "location": "Elche"})
comprobar(r.status_code == 201, "con el token caducado se puede volver a registrar (renovación)")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-EXP", "auth_token": r.json["auth_token"]}).status_code == 200, "el token nuevo funciona")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-EXP", "auth_token": tok_exp}).status_code == 401, "el token viejo ya no sirve")

# Incidencia de comunicación (clave distinta en un extremo)
state.alta_estac("WS-ERR", "Test")
comprobar(state.fij_error_com("WS-ERR", "Mensajes no comprensibles") is True, "se registra la incidencia de comunicación")
comprobar(state.obt_estacion_api("WS-ERR")["comm_error"] == "Mensajes no comprensibles", "la API la expone (Front)")
state.fij_error_com("WS-ERR", None)
comprobar(state.obt_estacion_api("WS-ERR")["comm_error"] is None, "la incidencia se limpia al recuperarse")

from src import api_central
api = api_central.app.test_client()
comprobar(api.put("/api/weather-status", json={}).status_code == 400, "weather-status sin available -> 400")
comprobar(api.put("/api/weather-status", json={"available": False}).json["available"] is False, "OpenWeather no disponible")
comprobar(api.get("/api/weather-status").json["available"] is False, "la API lo expone")
comprobar(api.put("/api/weather-status", json={"available": True}).json["available"] is True, "OpenWeather restablecido")

state.alta_estac("WS-REV", "Test")
state.fij_clave("WS-REV", crypto.nueva_clave())
state.revocar_clave("WS-REV")
comprobar(kafka_handlers.activar_estacion("WS-REV") is False, "no se activa una WS con la clave revocada")
state.alta_estac("WS-NOKEY", "Test")
state.cambiar_si("WS-NOKEY", (state.DISCONNECTED,), state.ACTIVE)
comprobar(state.res_riego("WS-NOKEY", "OP01")[0] is False, "no se riega sin clave de cifrado")
comprobar(web.delete("/registry/stations/WS-01", headers={"Authorization": "Bearer " + token}).status_code == 200, "baja con token correcto -> 200")
comprobar(web.post("/registry/verify", json={"ws_id": "WS-01", "auth_token": token}).status_code == 401, "tras la baja, verify falla")

# ---------------------------------------------------------------- TLS en sockets Monitor <-> Central
import socket as _socket
import ssl as _ssl
import threading as _threading
from common import tls as _tls
from common.protocol.standard_lrc import StandardLRCProtocol as _LRC
sys.path.append(os.path.join(raiz, "certs"))
import generar_certificados as _gencerts

carpeta_tls = tempfile.mkdtemp()
_gencerts.generar("192.0.2.10", carpeta_tls)
srv_ctx = socket_server.crear_contexto_tls(
    os.path.join(carpeta_tls, "cert.pem"),
    os.path.join(carpeta_tls, "key.pem"),
)
cli_ctx = _tls.crear_contexto_cliente(os.path.join(carpeta_tls, "ca.pem"))

tok_tls = web.post("/registry/stations", json={"ws_id": "WS-TLS", "location": "Alicante"}).json["auth_token"]

# 1) Handshake TLS válido por DNS ('central') + flujo StandardLRCProtocol completo
s_srv, s_cli = _socket.socketpair()
socket_server.cupo.acquire()
hilo = _threading.Thread(target=socket_server.atender_mon, args=(s_srv, _LRC, "10.0.0.99", srv_ctx), daemon=True)
hilo.start()
tls_cli = cli_ctx.wrap_socket(s_cli, server_hostname="central")
comprobar(tls_cli.version() in ("TLSv1.2", "TLSv1.3"), f"handshake TLS negociado ({tls_cli.version()})")
proto_tls = _LRC()
proto_tls.init_connection(tls_cli)
resp_tls = proto_tls.send_request(tls_cli, f"AUTH#WS-TLS#{tok_tls}")
comprobar(resp_tls.startswith("AUTH_OK#"), "AUTH sobre socket TLS + LRC -> AUTH_OK#clave")
comprobar(proto_tls.send_request(tls_cli, "PING") == "OK", "PING sobre socket TLS + LRC -> OK")
proto_tls.close_connection(tls_cli)
tls_cli.close()
hilo.join(timeout=3)
comprobar(not hilo.is_alive(), "atender_mon cierra limpio tras EOT en TLS")

# 2) Handshake TLS válido por IP SAN ('192.0.2.10')
s_srv, s_cli = _socket.socketpair()
socket_server.cupo.acquire()
hilo = _threading.Thread(target=socket_server.atender_mon, args=(s_srv, _LRC, "192.0.2.10", srv_ctx), daemon=True)
hilo.start()
tls_cli = cli_ctx.wrap_socket(s_cli, server_hostname="192.0.2.10")
proto_tls.init_connection(tls_cli)
resp_ip = proto_tls.send_request(tls_cli, f"AUTH#WS-TLS#{tok_tls}")
comprobar(resp_ip.startswith("AUTH_OK#"), "handshake TLS válido usando IP SAN (192.0.2.10)")
proto_tls.close_connection(tls_cli)
tls_cli.close()
hilo.join(timeout=3)

# 3) Rechazo por hostname no coincidente
s_srv, s_cli = _socket.socketpair()
socket_server.cupo.acquire()
hilo = _threading.Thread(target=socket_server.atender_mon, args=(s_srv, _LRC, "10.0.0.99", srv_ctx), daemon=True)
hilo.start()
fallo_host = False
try:
    cli_ctx.wrap_socket(s_cli, server_hostname="impostor.local")
except _ssl.SSLCertVerificationError:
    fallo_host = True
finally:
    s_cli.close()
    hilo.join(timeout=3)
comprobar(fallo_host, "cliente rechaza certificado con hostname no incluido en SAN")

# 4) Rechazo por CA no confiable
carpeta_otra = tempfile.mkdtemp()
_gencerts.generar("192.0.2.10", carpeta_otra)
otra_cli_ctx = _tls.crear_contexto_cliente(os.path.join(carpeta_otra, "ca.pem"))
s_srv, s_cli = _socket.socketpair()
socket_server.cupo.acquire()
hilo = _threading.Thread(target=socket_server.atender_mon, args=(s_srv, _LRC, "10.0.0.99", srv_ctx), daemon=True)
hilo.start()
fallo_ca = False
try:
    otra_cli_ctx.wrap_socket(s_cli, server_hostname="central")
except _ssl.SSLCertVerificationError:
    fallo_ca = True
finally:
    s_cli.close()
    hilo.join(timeout=3)
comprobar(fallo_ca, "cliente rechaza certificado firmado por una CA distinta")

# 5) Rechazo de cliente en texto plano (sin TLS) y auditoría TLS_ERROR
s_srv, s_cli = _socket.socketpair()
socket_server.cupo.acquire()
hilo = _threading.Thread(target=socket_server.atender_mon, args=(s_srv, _LRC, "10.0.0.99", srv_ctx), daemon=True)
hilo.start()
s_cli.sendall(b"\x05AUTH#WS-TLS#x\n")
s_cli.close()
hilo.join(timeout=3)
eventos_tls = [e for e in db.list_auditoria(limit=50) if e["action"] == "TLS_ERROR"]
comprobar(len(eventos_tls) >= 1 and eventos_tls[0]["level"] == "SECURITY", "cliente sin TLS rechazado y auditado como TLS_ERROR (SECURITY)")

ok, n = db.verificar_auditoria()
comprobar(ok and n > 0, f"la cadena de auditoría es íntegra ({n} eventos)")
con = db.obt_conex()
con.execute("UPDATE audit_logs SET details = 'manipulado' WHERE id = (SELECT MIN(id) + 1 FROM audit_logs)")
con.commit(); con.close()
ok, roto = db.verificar_auditoria()
comprobar(not ok, f"modificar un evento rompe la cadena (id {roto})")

print("\nTodos los tests de seguridad han pasado.")