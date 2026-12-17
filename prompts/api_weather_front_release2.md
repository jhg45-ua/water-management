# Prompts de IA y estado: API_Central, Auditoría base, WM_W y Front (Release 2)
**Asignatura:** Sistemas Distribuidos 2026/2027  
**Equipo:** Persona A (Héctor García García) · Persona B (Julián Hinojosa Gil)  
**Grupo:** 2  

Este fichero recoge las consultas realizadas a la IA por Julián Hinojosa Gil durante el desarrollo e integración de los módulos de contratos API REST, auditoría base, oficina meteorológica (`WM_W`), aplicación web (`Front`), contenedorización y validación del despliegue mixto de la Release 2. Todo el código entregado ha sido revisado, probado y comprendido para su defensa.

---

## 1. Persona B: Julián Hinojosa Gil (Contratos P2, API_Central, Auditoría base, WM_W y Front)
**Herramienta:** Gemini / Antigravity · **Periodo:** noviembre-diciembre de 2026

### 1.1. Diseño de contratos de arquitectura (`docs/contratos_p2.md`)
* **Consultas:** *"Define conmigo los contratos REST y de datos de la Release 2 entre WM_Registry, API_Central, WM_W y el Front manteniendo compatibilidad con la Release 1"*; revisión de códigos de estado HTTP, formato uniforme de errores y esquema SQLite (`stations` y `audit_logs`).
* **Resultado:** especificación cerrada en `docs/contratos_p2.md` con las rutas de `WM_Registry` (`/registry/stations`, `/registry/verify`), las rutas de `API_Central` (`/api/stations`, `/api/operators`, `/api/waterings`, `/api/audit`, `/api/weather/<ws_id>`, `/api/stations/<ws_id>/commands`), el formato estándar de sobres cifrados en Kafka y las tablas en SQLite.
* **Comprobación:** validación cruzada con los dos integrantes del grupo antes de implementar cada servicio en paralelo.

### 1.2. `API_Central` y base de datos de auditoría y clima (`WM_Central/`)
* **Consultas:** *"Implementa API_Central en Flask con CORS habilitado para el Front y los endpoints de consulta, órdenes manuales y alertas climáticas de WM_W"*; *"Amplía db.py y state.py para guardar estado climático, parada diferida (pending_weather_stop) y auditoría estructurada con IP origen, actor, acción y parámetros en JSON Lines"*.
* **Resultado:**
  * Implementación de `WM_Central/src/api_central.py` sin exponer nunca `symmetric_key` (solo `key_status` y `key_fingerprint`).
  * Manejo de `pending_weather_stop` en `state.py` y `kafka_handlers.py` para que, si llega una alerta climática durante un riego, el riego finalice con normalidad antes de pasar la WS a `OUT_OF_SERVICE`.
  * Captura de IP real en `WM_FO.py` (`_obtener_ip_local`) y `socket_server.py` para registrar `actor`, `ip`, `action`, `level`, `details` y `params` en SQLite y en `audit.jsonl`.
* **Comprobación:** pruebas de endpoints con `curl` y verificación de que la auditoría recoge altas, riegos autorizados/denegados, fugas y alertas climáticas sin duplicar avisos cada 4 s.

### 1.3. Oficina Meteorológica (`weather/src/WM_W.py`)
* **Consultas:** *"Crea el módulo WM_W que consulte OpenWeather Current weather data cada 4 segundos, detecte heladas (< 0 °C) o lluvia y permita cambiar ciudades en caliente sin reiniciar desde menú o desde cities.json"*.
* **Resultado:**
  * Implementación de `OficinaMeteorologica` y `GestorCiudades` en `weather/src/WM_W.py` con caché por ciudad dentro de cada ciclo (evitando peticiones repetidas a OpenWeather), menú interactivo (`1` ver clima, `2` cambiar ciudad, `3` quitar override, `4` recargar fichero) y detección automática de cambios en `weather/cities.json` por `mtime`.
  * Creación de `weather/Dockerfile`, `weather/start.sh`, `weather/requirements.txt` y servicio `weather` en `docker-compose.yml`.
* **Comprobación:** pruebas con ciudades por encima y por debajo de 0 °C y con lluvia, verificando la transición de la estación a `OUT_OF_SERVICE` y su restauración al recuperar clima favorable.

### 1.4. Frontend Web en Node.js (`front/`)
* **Consultas:** *"Crea una aplicación web sencilla en Node.js + Express que haga de proxy hacia API_Central y muestre un dashboard en tiempo real con estado de WS, registro, autenticación, huella de clave, operarios, riegos en curso, clima/alertas, errores y auditoría filtrable"*.
* **Resultado:**
  * Servidor `front/server.js` con `/health` y proxy `/api/*` hacia `API_CENTRAL_URL` (evitando problemas de CORS/puertos internos en Docker y AWS).
  * Interfaz web en `front/public/index.html`, `app.js` y `styles.css` con refresco periódico, banners de alerta, acciones manuales (`start`, `block`, `activate`, `revoke_key`) y filtros en la tabla de auditoría.
  * Suite de pruebas automatizadas en `front/test/server.test.js` (`node --test`).
* **Comprobación:** ejecución de `npm test` (6/6 tests pasando) y prueba visual en navegador contra `API_Central`.

### 1.5. Revisión integral, CI/CD y preparación del despliegue mixto
* **Consultas:** *"Comprueba todas las ramas frente al enunciado de la Release 2 y dime qué falta para entregar"*; *"Prepara el guion paso a paso para validar el despliegue distribuido (AWS + PC Lab 1 + PC Lab 2) y sacar las evidencias de la memoria"*.
* **Resultado:**
  * Unificación de ramas, ajuste de `TOKEN_TTL` configurable por defecto a `86400` s en `docker-compose.yml` (manteniendo `TOKEN_TTL=30` como opción para pruebas de caducidad).
  * Actualización de `.github/workflows/ci-cd.yml` para validar la construcción Docker de los 7 módulos (incluido `WM_Registry`) y preservar `.env` y certificados en los redespliegues por SSH en AWS EC2.
* **Comprobación:** ejecución completa de `compileall`, `tests/test_protocol.py` (`lrc` y `line`), `tests/test_seguridad.py` y `front` `npm test` antes de desplegar en el escenario real de laboratorio.
