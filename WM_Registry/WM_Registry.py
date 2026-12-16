import hashlib
import os
import re
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta

from flask import Flask, jsonify, request

puerto = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 5001))
ruta_bd = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("DB_PATH", "registry.db")
carpeta_certs = sys.argv[3] if len(sys.argv) > 3 else os.environ.get("CERT_DIR", "certs")

app = Flask(__name__)


def obt_conex():
    conexion = sqlite3.connect(ruta_bd)
    conexion.row_factory = sqlite3.Row
    return conexion


def ahora():
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


TOKEN_TTL = int(os.environ.get("TOKEN_TTL", 86400))  # segundos de validez del token (por defecto 24 h)


def caduca_en():
    return (datetime.utcnow() + timedelta(seconds=TOKEN_TTL)).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def ini_bd():
    conexion = obt_conex()
    conexion.execute(
        "CREATE TABLE IF NOT EXISTS registered_stations ("
        "ws_id TEXT PRIMARY KEY, location TEXT NOT NULL, token_hash TEXT NOT NULL, registered_at TEXT NOT NULL)"
    )
    try:
        conexion.execute("ALTER TABLE registered_stations ADD COLUMN expires_at TEXT")  # tokens caducables
    except sqlite3.OperationalError:
        pass  # la columna ya existe
    conexion.commit()
    conexion.close()


def token_valido(ws_id, token, comprobar_caducidad=True):
    # Devuelve la fila de la estación si el token es el suyo (y no ha caducado), o None
    conexion = obt_conex()
    fila = conexion.execute("SELECT * FROM registered_stations WHERE ws_id = ?", (ws_id,)).fetchone()
    conexion.close()

    if fila is None:
        return None

    # compare_digest: el tiempo de respuesta no delata cuántos caracteres del hash coinciden
    if secrets.compare_digest(fila["token_hash"], hash_token(token)):
        if comprobar_caducidad and token_caducado(fila):
            return None
        return fila
    return None


def token_caducado(fila):
    return bool(fila["expires_at"]) and fila["expires_at"] < ahora()  # formato ISO: se compara como texto


def log(texto):
    print(ahora(), "[REGISTRY]", texto, flush=True)


@app.route("/registry/stations", methods=["POST"])
def alta():
    datos = request.get_json(silent=True) or {}
    ws_id = str(datos.get("ws_id", "")).strip()
    location = str(datos.get("location", "")).strip()

    if not ws_id or not location:
        return jsonify({"error": "Missing ws_id or location"}), 400
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", ws_id) or len(location) > 60:
        return jsonify({"error": "Missing ws_id or location"}), 400

    token = "tok_" + secrets.token_urlsafe(24)  # 192 bits aleatorios
    registrada = ahora()
    caduca = caduca_en()

    conexion = obt_conex()
    try:
        previa = conexion.execute("SELECT * FROM registered_stations WHERE ws_id = ?", (ws_id,)).fetchone()
        if previa is not None and not token_caducado(previa):
            log(f"alta rechazada: {ws_id} ya está registrada (desde {request.remote_addr})")
            return jsonify({"error": f"Station {ws_id} is already registered"}), 409

        # Alta nueva, o renovación si el token anterior ya caducó
        conexion.execute(
            "INSERT OR REPLACE INTO registered_stations (ws_id, location, token_hash, registered_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (ws_id, location, hash_token(token), registrada, caduca),
        )
        conexion.commit()
    finally:
        conexion.close()

    log(f"alta: {ws_id} en '{location}' (desde {request.remote_addr})")
    return jsonify({"ws_id": ws_id, "location": location, "auth_token": token, "registered_at": registrada, "expires_at": caduca}), 201


@app.route("/registry/stations", methods=["GET"])
def listar():
    conexion = obt_conex()
    filas = conexion.execute("SELECT ws_id, location, registered_at FROM registered_stations ORDER BY ws_id").fetchall()
    conexion.close()
    return jsonify({"stations": [dict(f) for f in filas]}), 200


@app.route("/registry/stations/<ws_id>", methods=["DELETE"])
def baja(ws_id):
    cabecera = request.headers.get("Authorization", "")
    token = cabecera[7:] if cabecera.startswith("Bearer ") else ""

    conexion = obt_conex()
    existe = conexion.execute("SELECT 1 FROM registered_stations WHERE ws_id = ?", (ws_id,)).fetchone()
    conexion.close()

    if existe is None:
        return jsonify({"error": f"Station {ws_id} not found"}), 404

    if not token or token_valido(ws_id, token, comprobar_caducidad=False) is None:
        log(f"baja rechazada: token incorrecto para {ws_id} (desde {request.remote_addr})")
        return jsonify({"error": "Invalid or missing auth_token"}), 401

    conexion = obt_conex()
    conexion.execute("DELETE FROM registered_stations WHERE ws_id = ?", (ws_id,))
    conexion.commit()
    conexion.close()

    log(f"baja: {ws_id} (desde {request.remote_addr})")
    return jsonify({"ws_id": ws_id, "deleted": True}), 200


@app.route("/registry/verify", methods=["POST"])
def verificar():
    datos = request.get_json(silent=True) or {}
    ws_id = str(datos.get("ws_id", "")).strip()
    token = str(datos.get("auth_token", ""))

    if not ws_id or not token:
        return jsonify({"error": "Missing ws_id or auth_token"}), 400

    fila = token_valido(ws_id, token)
    if fila is None:
        conexion = obt_conex()
        previa = conexion.execute("SELECT * FROM registered_stations WHERE ws_id = ?", (ws_id,)).fetchone()
        conexion.close()
        if previa is not None and token_caducado(previa) and token_valido(ws_id, token, comprobar_caducidad=False):
            log(f"verify con token caducado para {ws_id} (desde {request.remote_addr})")
            return jsonify({"valid": False, "error": "Token expired"}), 401
        log(f"verify fallido para {ws_id} (desde {request.remote_addr})")
        return jsonify({"valid": False, "error": "Invalid credentials"}), 401

    return jsonify({"valid": True, "ws_id": ws_id, "location": fila["location"], "expires_at": fila["expires_at"]}), 200


if __name__ == "__main__":
    ini_bd()

    cert = os.path.join(carpeta_certs, "cert.pem")
    clave = os.path.join(carpeta_certs, "key.pem")

    if not (os.path.exists(cert) and os.path.exists(clave)):
        print(f"No se encuentran {cert} y {clave}. Generarlos con certs/generar_certificados.sh")
        sys.exit(1)

    log(f"WM_Registry en https://0.0.0.0:{puerto} (BD: {ruta_bd})")
    app.run(host="0.0.0.0", port=puerto, ssl_context=(cert, clave), threaded=True)