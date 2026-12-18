# API_Central.py
# Servicio REST independiente de la Central (P2).
# Expone el puerto público 8000 para Front y WM_W y reenvía las operaciones al endpoint interno de WM_Central.

import logging
import os
import sys
import threading
from urllib.parse import quote

import requests
from flask import Flask, Response, jsonify, request


def create_app(central_url=None, session=None, timeout=None):
    app = Flask(__name__)
    base_url = (central_url or os.environ.get("CENTRAL_INTERNAL_URL", "http://central:8001")).rstrip("/")
    upstream_timeout = float(timeout if timeout is not None else os.environ.get("UPSTREAM_TIMEOUT", 5.0))
    local_sessions = threading.local()

    def _sesion():
        if session is not None:
            return session
        if not hasattr(local_sessions, "http"):
            local_sessions.http = requests.Session()
        return local_sessions.http

    @app.after_request
    def añadir_cors(respuesta):
        respuesta.headers["Access-Control-Allow-Origin"] = "*"
        respuesta.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        respuesta.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return respuesta

    def _ip_cliente():
        return request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()

    def _reenviar(metodo, ruta, params=None, payload=None):
        headers = {
            "X-Forwarded-For": _ip_cliente(),
            "Accept": "application/json",
        }
        try:
            resp = _sesion().request(
                metodo,
                f"{base_url}{ruta}",
                params=params,
                json=payload,
                headers=headers,
                timeout=upstream_timeout,
            )
        except requests.RequestException:
            return jsonify({"error": "WM_Central no disponible"}), 503

        return Response(
            resp.content,
            status=resp.status_code,
            content_type=resp.headers.get("Content-Type", "application/json"),
        )

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok", "central_url": base_url}), 200

    # --- Consultas de estado (Front y WM_W) ---

    @app.route("/api/stations", methods=["GET"])
    def listar_estaciones():
        return _reenviar("GET", "/api/stations")

    @app.route("/api/stations/<ws_id>", methods=["GET"])
    def detalle_estacion(ws_id):
        return _reenviar("GET", f"/api/stations/{quote(ws_id, safe='')}")

    @app.route("/api/operators", methods=["GET"])
    def listar_operarios():
        return _reenviar("GET", "/api/operators")

    @app.route("/api/waterings", methods=["GET"])
    def listar_riegos():
        return _reenviar("GET", "/api/waterings")

    @app.route("/api/audit", methods=["GET"])
    def listar_auditoria():
        if "limit" in request.args:
            try:
                int(request.args["limit"])
            except ValueError:
                return jsonify({"error": "Invalid limit parameter"}), 400
        return _reenviar("GET", "/api/audit", params=request.args.to_dict(flat=True))

    @app.route("/api/audit/verify", methods=["GET"])
    def verificar_auditoria():
        return _reenviar("GET", "/api/audit/verify")

    # --- Clima y alertas meteorológicas (WM_W) ---

    @app.route("/api/weather/<ws_id>", methods=["PUT"])
    def actualizar_clima(ws_id):
        datos = request.get_json(silent=True) or {}
        requeridos = ("city", "temp_c", "condition", "alert")
        if any(campo not in datos for campo in requeridos):
            return jsonify({"error": "Missing required weather fields"}), 400

        try:
            float(datos["temp_c"])
        except (TypeError, ValueError):
            return jsonify({"error": "temp_c must be a number"}), 400

        return _reenviar("PUT", f"/api/weather/{quote(ws_id, safe='')}", payload=datos)

    @app.route("/api/weather-status", methods=["GET"])
    def estado_clima():
        return _reenviar("GET", "/api/weather-status")

    @app.route("/api/weather-status", methods=["PUT"])
    def actualizar_estado_clima():
        datos = request.get_json(silent=True) or {}
        if "available" not in datos:
            return jsonify({"error": "Missing available field"}), 400
        return _reenviar("PUT", "/api/weather-status", payload=datos)

    @app.route("/api/weather/<ws_id>/alert", methods=["DELETE"])
    def cancelar_alerta(ws_id):
        return _reenviar("DELETE", f"/api/weather/{quote(ws_id, safe='')}/alert")

    # --- Órdenes manuales desde el Front ---

    @app.route("/api/stations/<ws_id>/commands", methods=["POST"])
    def ejecutar_orden(ws_id):
        datos = request.get_json(silent=True) or {}
        accion = str(datos.get("action", "")).strip().lower()
        if accion not in {"start", "block", "activate", "revoke_key"}:
            return jsonify({"error": "Invalid action"}), 400
        return _reenviar("POST", f"/api/stations/{quote(ws_id, safe='')}/commands", payload=datos)

    return app


app = create_app()


if __name__ == "__main__":
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", os.environ.get("API_PORT", 8000)))
    central_url = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("CENTRAL_INTERNAL_URL", "http://central:8001")
    app = create_app(central_url=central_url)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    print(f"[API_CENTRAL] API REST disponible en http://0.0.0.0:{puerto} (Central interna: {central_url})")
    app.run(host="0.0.0.0", port=puerto, threaded=True, use_reloader=False)
