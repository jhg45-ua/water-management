import os
import sys
import tempfile
import types
from urllib.parse import urlsplit

import requests

raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(raiz)
sys.path.append(os.path.join(raiz, "WM_Central"))
sys.path.append(os.path.join(raiz, "API_Central"))

try:
    import kafka  # noqa: F401
except ImportError:
    kafka = types.ModuleType("kafka")
    kafka.KafkaProducer = kafka.KafkaConsumer = object
    errors = types.ModuleType("kafka.errors")
    errors.NoBrokersAvailable = Exception
    sys.modules["kafka"] = kafka
    sys.modules["kafka.errors"] = errors

from common import crypto
from database import db
from src import api_central as wm_central_api
from src import kafka_handlers, state
import API_Central


def comprobar(condicion, texto):
    if not condicion:
        print("FALLO:", texto)
        sys.exit(1)
    print("ok:", texto)


class ProductorFalso:
    def __init__(self):
        self.enviados = []

    def send(self, topic, key=None, value=None):
        self.enviados.append((topic, key, value))


class RespuestaEnMemoria:
    def __init__(self, flask_resp):
        self.content = flask_resp.get_data()
        self.status_code = flask_resp.status_code
        self.headers = dict(flask_resp.headers)


class SesionEnMemoria:
    def __init__(self, central_client):
        self.central_client = central_client
        self.caida = False
        self.ultima_url = None
        self.ultimos_headers = None

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.ultima_url = url
        self.ultimos_headers = dict(headers or {})
        if self.caida:
            raise requests.exceptions.ConnectionError("WM_Central unreachable")

        ruta = urlsplit(url).path or "/"
        resp = self.central_client.open(
            ruta,
            method=method,
            query_string=params,
            json=json,
            headers=headers,
        )
        return RespuestaEnMemoria(resp)


carpeta = tempfile.mkdtemp()
db.ini_bd(os.path.join(carpeta, "wm.db"))
db.alta_oper("OP01", "Operario 1")
state.cargar_bd()
state.alta_estac("WS-01", "Alicante")
state.cambiar_si("WS-01", (state.DISCONNECTED,), state.ACTIVE)
state.fij_clave("WS-01", crypto.nueva_clave())

productor = ProductorFalso()
kafka_handlers.productor = productor

sesion = SesionEnMemoria(wm_central_api.app.test_client())
app = API_Central.create_app("http://central:8001", session=sesion)
api = app.test_client()

# 1. Health y cabeceras CORS
r = api.get("/health")
comprobar(
    r.status_code == 200 and r.json == {"status": "ok", "central_url": "http://central:8001"},
    "GET /health devuelve ok y la URL interna de Central",
)
comprobar(r.headers.get("Access-Control-Allow-Origin") == "*", "CORS en GET /health")

r_opt = api.options("/api/stations")
comprobar(
    "PUT" in (r_opt.headers.get("Access-Control-Allow-Methods") or ""),
    "CORS en OPTIONS /api/stations",
)

# 2. Validaciones locales en API_Central (400) con cabeceras CORS
r = api.get("/api/audit?limit=abc")
comprobar(
    r.status_code == 400 and r.headers.get("Access-Control-Allow-Origin") == "*",
    "audit con limit no entero -> 400 con CORS",
)
comprobar(
    api.put("/api/weather/WS-01", json={"city": "Alicante"}).status_code == 400,
    "weather sin campos obligatorios -> 400",
)
comprobar(
    api.put(
        "/api/weather/WS-01",
        json={"city": "Alicante", "temp_c": "mal", "condition": "Clear", "alert": False},
    ).status_code == 400,
    "weather con temp_c inválido -> 400",
)
comprobar(
    api.put("/api/weather-status", json={}).status_code == 400,
    "weather-status sin available -> 400",
)
comprobar(
    api.post("/api/stations/WS-01/commands", json={"action": "unknown"}).status_code == 400,
    "orden con acción inválida -> 400",
)

# 3. Reenvío completo contra WM_Central en memoria
r = api.get("/api/stations")
comprobar(
    r.status_code == 200 and len(r.json["stations"]) == 1 and r.json["stations"][0]["ws_id"] == "WS-01",
    "GET /api/stations reenviado correctamente",
)
comprobar(
    api.get("/api/stations/WS-01").status_code == 200,
    "GET /api/stations/WS-01 -> 200",
)
comprobar(
    api.get("/api/stations/WS-NOEXISTE").status_code == 404,
    "GET /api/stations/WS-NOEXISTE -> 404",
)
comprobar(
    api.get("/api/operators").json["operators"][0]["operator_id"] == "OP01",
    "GET /api/operators devuelve operarios",
)
comprobar(
    api.get("/api/waterings").json["waterings"] == [],
    "GET /api/waterings devuelve lista vacía",
)

comprobar(
    api.put("/api/weather-status", json={"available": False}).json["available"] is False,
    "PUT /api/weather-status -> False",
)
comprobar(
    api.get("/api/weather-status").json["available"] is False,
    "GET /api/weather-status -> False",
)
comprobar(
    api.put("/api/weather-status", json={"available": True}).json["available"] is True,
    "PUT /api/weather-status -> True",
)

# 4. Propagación de IP real (X-Forwarded-For / REMOTE_ADDR) y ciclo clima + órdenes
r = api.put(
    "/api/weather/WS-01",
    json={
        "city": "Oslo",
        "temp_c": -3.0,
        "condition": "Snow",
        "alert": True,
        "reason": "Temperatura inferior a 0 °C",
    },
    environ_base={"REMOTE_ADDR": "192.168.1.42"},
)
comprobar(
    r.status_code == 200 and r.json["status"] == "OUT_OF_SERVICE",
    "PUT /api/weather/WS-01 alerta bloquea la estación",
)

eventos_alerta = db.list_auditoria(limit=10, action="WEATHER_ALERT")
comprobar(
    len(eventos_alerta) == 1 and eventos_alerta[0]["ip"] == "192.168.1.42",
    "API_Central propaga la IP real del cliente en X-Forwarded-For hasta audit_logs",
)

r = api.delete("/api/weather/WS-01/alert", headers={"X-Forwarded-For": "10.20.30.40"})
comprobar(
    r.status_code == 200 and r.json["weather_alert"] is False and r.json["status"] == "ACTIVE",
    "DELETE /api/weather/WS-01/alert reactiva la estación",
)

comprobar(
    api.post("/api/stations/WS-01/commands", json={"action": "block"}).json["ok"] is True,
    "POST /api/stations/WS-01/commands block -> ok",
)
comprobar(
    api.post("/api/stations/WS-01/commands", json={"action": "activate"}).json["ok"] is True,
    "POST /api/stations/WS-01/commands activate -> ok",
)
comprobar(
    api.post("/api/stations/WS-01/commands", json={"action": "revoke_key"}).json["ok"] is True,
    "POST /api/stations/WS-01/commands revoke_key -> ok",
)

r_audit = api.get("/api/audit?level=WARNING&limit=10")
comprobar(
    r_audit.status_code == 200 and any(ev["action"] == "WEATHER_ALERT" for ev in r_audit.json["events"]),
    "GET /api/audit filtra por level y limit",
)
r_verify = api.get("/api/audit/verify")
comprobar(
    r_verify.status_code == 200 and r_verify.json["valid"] is True,
    "GET /api/audit/verify valida la cadena de auditoría",
)

# 5. Caída de WM_Central -> 503 controlado con CORS
sesion.caida = True
for metodo, ruta, kwargs in [
    ("GET", "/api/stations", {}),
    ("PUT", "/api/weather/WS-01", {"json": {"city": "Alicante", "temp_c": 20, "condition": "Clear", "alert": False}}),
    ("POST", "/api/stations/WS-01/commands", {"json": {"action": "block"}}),
]:
    r_err = getattr(api, metodo.lower())(ruta, **kwargs)
    comprobar(
        r_err.status_code == 503
        and r_err.json == {"error": "WM_Central no disponible"}
        and r_err.headers.get("Access-Control-Allow-Origin") == "*",
        f"{metodo} {ruta} con Central caída -> 503 controlado con CORS",
    )

print("\nTodos los tests de API_Central han pasado.")
