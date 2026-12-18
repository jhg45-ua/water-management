# Práctica Sistemas Distribuidos: Water Management Network

- **Curso:** 2026/2027
- **Asignatura:** Sistemas Distribuidos
- **Autores:** 
  - Julián Hinojosa (DNI: 48795869N)
  - Héctor García (DNI: 48770607G)

---

## 1. Descripción del proyecto
Este proyecto implementa la simulación de un sistema distribuido para la gestión y monitorización en tiempo real del riego urbano (Water Management). 

Combina dos paradigmas de comunicación:
- **Sockets TCP síncronos** (con empaquetado seguro STX/ETX/LRC) para la autenticación, registro y supervisión de salud entre estaciones y la central.
- **Streaming de eventos asíncrono con Apache Kafka** para el envío de órdenes de riego, telemetría continua de caudal en tiempo real y notificaciones a operarios.
- **Base de datos relacional SQLite** para la persistencia del estado del sistema, estaciones y operarios autorizados.

---

## 2. Componentes y parámetros de ejecución

El sistema está dividido en los siguientes componentes:

### WM_Central (Core System)
Módulo central que coordina la red, gestiona la base de datos SQLite y expone un panel de monitorización web (puerto 8080).
- Escucha conexiones de sockets de los monitores de las estaciones.
- Publica y consume eventos de Kafka para el control del riego.
- Mantiene los estados de cada WS: Disponible (verde), Regando (verde parpadeante), Fuga (rojo), Fuera de servicio (naranja) y Desconectada (gris).

**Ejecución:**
```bash
python3 WM_Central.py <puerto_socket> <ip_kafka:puerto_kafka> [ruta_bd]
```
*Ejemplo:* `python3 WM_Central/WM_Central.py 5000 localhost:9092 WM_Central/database/wm.db`

---

### Watering Station (WS)
Cada estación simula un punto de riego físico y consta de dos procesos:

1. **WM_WS_M (Monitor):**
   - Se conecta por socket a `WM_Central` para autenticar y registrar la estación (ID y ubicación).
   - Abre un socket local para recibir la conexión de su `WM_WS_E` (Engine).
   - Envía cada segundo una comprobación de salud (heartbeat). Si el Engine no responde o reporta KO, envía a la Central un aviso de avería (fuga).

   **Ejecución:**
   ```bash
   python3 ws/monitor/WM_WS_M.py <puerto_engine> <ip_central:puerto_central> <id_ws> [ubicacion] [protocolo]
   ```
   *Ejemplo:* `python3 ws/monitor/WM_WS_M.py 6001 localhost:5000 WS-01 "Parque Central" lrc`

2. **WM_WS_E (Engine):**
   - Se conecta al socket local del Monitor y al bus de eventos Kafka.
   - Al activarse un riego, abre la electroválvula simulada y publica cada segundo el caudal (litros/min) y volumen acumulado.
   - En ejecución permite pulsar una tecla en la consola para simular una avería y reportar un KO al Monitor.

   **Ejecución:**
   ```bash
   python3 ws/engine/WM_WS_E.py <ip_kafka:puerto_kafka> <ip_monitor:puerto_monitor> [protocolo]
   ```
   *Ejemplo:* `python3 ws/engine/WM_WS_E.py localhost:9092 localhost:6001 lrc`

---

### WM_FO (Field Operators)
Aplicación de consola utilizada por los operarios de mantenimiento para solicitar el riego de una estación.
- **Modo manual:** Permite seleccionar la estación y la duración directamente desde un menú.
- **Modo fichero:** Lee una lista de peticiones desde un archivo de texto (ej. `servicios_ejemplo.txt`), esperando 4 segundos entre servicios.

**Ejecución:**
```bash
python3 operator/src/WM_FO.py <ip_kafka:puerto_kafka> <id_operador> [fichero_servicios]
```
*Ejemplos:*
```bash
# Modo manual interactivo
python3 operator/src/WM_FO.py localhost:9092 OP01

# Modo por fichero de comandos
python3 operator/src/WM_FO.py localhost:9092 OP01 operator/servicios_ejemplo.txt
```

---

## 3. Protocolos de comunicación (Sockets)

El proyecto incluye una arquitectura modular extensible basada en la interfaz abstracta `BaseProtocol` (`common/protocol/base.py`), ofreciendo dos implementaciones intercambiables:

1. **Protocolo Estándar LRC (`StandardLRCProtocol`, opción por defecto `lrc`):**
   - Recomendado en la especificación oficial de la práctica.
   - Formato de trama: `<STX><DATA><ETX><LRC>`.
   - `STX` (byte `0x02`, inicio de texto) y `ETX` (byte `0x03`, fin de texto).
   - `LRC` (*Longitudinal Redundancy Check*): Checksum XOR byte a byte del mensaje de datos para validar su integridad a nivel de aplicación.
   - Control de flujo y sincronización mediante tramas de saludo y confirmación (`<ENQ>`, `<ACK>`, `<NACK>` y `<EOT>`).

2. **Protocolo Delimitado por Línea (`LineDelimitedProtocol`, opción `line`):**
   - Protocolo alternativo ligero y de alto rendimiento basado en saltos de línea (`\n`).
   - Comunicación directa y sin sobrecarga de tramas de control, confiando la integridad de los paquetes a las garantías nativas del protocolo de transporte TCP.
   - Propuesta de mejora del equipo para comparar en el benchmark la reducción de sobrecarga frente al protocolo estándar.

Ambos protocolos son intercambiables dinámicamente mediante el argumento `[protocolo]` (`lrc` o `line`) al lanzar `WM_Central.py`, `WM_WS_M.py` o mediante la variable de entorno `PROTO=line` en Docker.

Adicionalmente, se incluye la suite comparativa `tests/benhmark_protocol.py` que permite medir el tiempo total, la latencia media (ms) y el *throughput* (req/s) de ambos protocolos.

---

## 4. Guía de despliegue

### Despliegue en entorno local (Docker)

1. **Arrancar Kafka y Central:**
   ```bash
   docker compose up -d
   ```
   El panel de monitorización quedará accesible en `http://localhost:8080`.

2. **Arrancar N Estaciones de Riego (Monitor y Engine en contenedores independientes):**
   Se proporciona el script `launch_ws.sh` que levanta cada estación como dos contenedores separados (`ws-XX-monitor` y `ws-XX-engine`) interconectados por red interna Docker:
   ```bash
   ./launch_ws.sh 3         # Lanza WS-01, WS-02 y WS-03 (6 contenedores en total: 3 monitores + 3 engines)
   ./launch_ws.sh status    # Muestra el estado de todas las estaciones y sus contenedores
   ./launch_ws.sh stop      # Detiene y elimina todas las estaciones
   ```
   *Para interactuar o simular una avería por teclado en el Engine:*
   ```bash
   docker attach ws-01-engine   # Pulsar 'k' avería, 'r' recuperar, 'm [seg]' riego manual (Salir: Ctrl+P, Ctrl+Q)
   ```
   *Para simular una caída del Engine (y verificar que el Monitor reporta la avería a Central):*
   ```bash
   docker stop ws-01-engine     # Central marcará la estación en avería/fuga
   docker start ws-01-engine    # El Engine reconecta con el Monitor y recupera el servicio
   ```

3. **Arrancar Operario (WM_FO):**
   ```bash
   # Construir imagen del operario si no existe:
   docker build -t wm-fo -f operator/Dockerfile .

   # Modo interactivo mediante Docker:
   docker run -it --rm --network water-management_default \
     -e KAFKA_SERVERS=kafka:19092 -e ID_OPERADOR=OP01 wm-fo
   ```

---

### Despliegue distribuido para evaluación (Escenario de laboratorio)

Siguiendo el esquema obligatorio del enunciado (Cloud + Laboratorio con 2 PCs):

1. **Cloud (AWS):**
   - Despliegue de **Kafka**, **WM_Central** (BD SQLite en `/data/wm.db`), **API_Central**, **WM_Registry** y **Front**.
   - `WM_Central` expone el puerto de sockets (`5050` en el host, `5000` dentro del contenedor) y el panel web (`8080`), además de su endpoint interno en `8001` dentro de la red Docker.
   - `API_Central` (`api-central`) corre en su propio contenedor exponiendo el puerto `8000` hacia el exterior (`Front` y `WM_W`). Para simular su caída/recuperación de forma independiente sin parar los riegos:
     ```bash
     docker compose stop api-central
     docker compose start api-central
     ```

2. **PC LAB 1 (Operarios):**
   - Ejecución de las instancias de `WM_FO` apuntando al Kafka desplegado en AWS:
     ```bash
     # Construir imagen (si se ejecuta por primera vez):
     docker build -t wm-fo -f operator/Dockerfile .

     # Modo manual interactivo con Docker (obligatorio según pág. 13 del enunciado):
     docker run -it --rm \
       -e KAFKA_SERVERS="<HOST_AWS>:9092" \
       -e ID_OPERADOR="OP01" \
       wm-fo

     # Modo automático por fichero de comandos (lote de pruebas):
     docker run -it --rm \
       -e KAFKA_SERVERS="<HOST_AWS>:9092" \
       -e ID_OPERADOR="OP02" \
       -e FICHERO_SERVICIOS="operator/servicios_evaluacion.txt" \
       wm-fo
     ```

   - WM_W (oficina meteorológica) también en Docker, apuntando a API_Central de AWS:
     ```bash
     docker build -t wm-weather -f weather/Dockerfile .

     docker run -dit --name wm-weather \
       -e API_CENTRAL_URL="http://<HOST_AWS>:8000" \
       -e OPENWEATHER_API_KEY="<api_key>" \
       -v "$(pwd)/weather/cities.json:/app/weather/cities.json" \
       wm-weather

     docker attach wm-weather
     ```

3. **PC LAB 2 (Estaciones de riego):**
   - Ejecución masiva automatizada con el script parametrizado para AWS (despliega Monitor y Engine en contenedores independientes):
     ```bash
     CENTRAL_ADDR="<HOST_AWS>:5050" KAFKA_SERVERS="<HOST_AWS>:9092" ./launch_ws.sh 2
     ```
   - O bien despliegue individual contenedor por contenedor:
     ```bash
     # Red común para resolución DNS entre contenedores de la estación
     docker network create water-management_net 2>/dev/null || true

     # Contenedor 1: Monitor
     docker run -d --name ws-01-monitor --network water-management_net \
       -e CENTRAL_ADDR="<HOST_AWS>:5050" \
       -e ID_WS="WS-01" \
       -e LOCATION="Parque Norte" \
       ws-monitor

     # Contenedor 2: Engine
     docker run -dit --name ws-01-engine --network water-management_net \
       -e KAFKA_SERVERS="<HOST_AWS>:9092" \
       -e MONITOR_ADDR="ws-01-monitor:6001" \
       ws-engine
     ```

---

### Release 2

- `WM_Registry/` (puerto 5001, HTTPS): alta, baja y verificación de estaciones. Los tokens caducan (`TOKEN_TTL`, 86400 s) y solo se guarda su hash.
- `API_Central/` (contenedor independiente `api-central`, puerto `8000`): API REST pública que valida peticiones, añade CORS y se comunica internamente con `WM_Central` (`central:8001`).
- Tests de seguridad y API_Central: `python tests/test_seguridad.py` y `python tests/test_api_central.py`
- `weather/` (WM_W) y `front/` (puerto 3000).
- Los sockets `WM_WS_M` ↔ `WM_Central` van cifrados con TLS 1.2+ (`CENTRAL_TLS=1`) usando `certs/ca.pem` en los Monitores y `certs/cert.pem` + `certs/key.pem` en Central (desactivable con `CENTRAL_TLS=0` en pruebas locales sin certificados).
- Los certificados no se suben a git. Se generan en el servidor con `./certs/generar_certificados.sh <IP_AWS>` (incluye SAN `central`, `registry`, `localhost`, `127.0.0.1` y `<IP_AWS>`) y a los demás PCs solo se copia `certs/ca.pem`.
- Puertos de AWS a abrir: 22, 5001, 5050, 8080, 8000, 3000 y 9092.

---

## 5. Estructura del repositorio

```text
├── WM_Central/         # Servidor central, base de datos SQLite, panel web y API interna (:8001)
├── API_Central/        # Contenedor independiente API_Central (puerto público :8000)
├── ws/                 # Estación de riego
│   ├── monitor/        # Monitor WM_WS_M, Dockerfile y script de arranque
│   └── engine/         # Engine WM_WS_E, Dockerfile y script de arranque
├── operator/           # Aplicación del operario WM_FO y ficheros de servicios
├── common/             # Protocolo sockets STX/ETX/LRC, serialización y tópicos
├── WM_Registry/        # Registry (API REST por HTTPS)
├── weather/            # WM_W (OpenWeather)
├── front/              # Front web (Node.js)
├── certs/              # Generador de certificados
├── launch_ws.sh        # Script bash para automatizar el despliegue de estaciones (Monitor + Engine)
├── docker-compose.yml  # Definición de servicios para Kafka, Central y WS
├── prompts/            # Registro de prompts de IA según la normativa de la práctica
└── tests/              # Pruebas unitarias y benchmarks de sockets
```