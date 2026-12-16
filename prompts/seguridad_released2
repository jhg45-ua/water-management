# Prompts de IA y estado: Release 2 (API REST y Seguridad)
**Asignatura:** Sistemas Distribuidos 2026/2027  
**Equipo:** Persona A (Héctor García García) · Persona B (Julián Hinojosa Gil)  
**Grupo:** 2  

Este fichero recoge las consultas realizadas a la IA para resolver dudas conceptuales, depurar errores de ejecución, contrastar la implementación con la teoría y verificar el cumplimiento de los requisitos de la Release 2, así como el estado de cada módulo. Todo el código se ha revisado línea a línea, probado y lo podemos explicar.

## 1. Reparto y estado por módulo

| Módulo | Quién | Estado |
| :--- | :--- | :--- |
| WM_Registry (alta, baja, verify, HTTPS, tokens con caducidad) | Héctor | Hecho y probado |
| Certificados (CA propia, ca.pem, cert.pem) | Héctor | Hecho y probado |
| Autenticación Central ↔ WS (AUTH#id#token, AUTH_OK#clave) | Héctor | Hecho y probado |
| Cifrado AES-256-GCM, clave por WS, revocación y comm_error | Héctor | Hecho y probado |
| Monitor (menú de registro y autenticación) y Engine (cifrado) | Héctor | Hecho y probado |
| Auditoría encadenada con SHA-256 | Héctor (cadena) y Julián (base: IP, params, JSON Lines) | Hecho y probado |
| API_Central (estaciones, operarios, riegos, auditoría, órdenes) | Julián (base), Héctor (revocar clave, verificar auditoría, weather-status, token_expires_at) | Hecho |
| WM_W (OpenWeather, ciudades en caliente, alertas) | Julián | Hecho, aviso de OpenWeather caído añadido por Héctor |
| Front (panel web) | Julián (base), Héctor (comm_error, clima caído, token) | Hecho |
| Docker, docker-compose, CI/CD y launch_ws.sh | Los dos | Hecho |
| Despliegue en AWS y PCs del laboratorio | Los dos | Pendiente de comprobar en el escenario real |

## 2. Persona A: Héctor García García (Seguridad, Registry, Central y WS)
**Herramienta:** Claude (Anthropic) · **Periodo:** noviembre-diciembre de 2026

### 2.1. Dudas sobre el flujo de seguridad y autenticación
* **Consultas:** dudas sobre cómo estructurar el flujo de autenticación por socket (`AUTH#ws#token → AUTH_OK#clave`), la gestión de claves simétricas únicas por estación con revocación/restauración, el cifrado en el Engine y la configuración de certificados TLS en `WM_Registry`.
* **Resultado:** aclaración del funcionamiento de cada fase del protocolo de seguridad y de la comunicación entre componentes.
* **Comprobación:** pruebas con un Registry HTTPS real, rechazo de tokens falsos, revocación y reautenticación.

### 2.2. Revisión de ficheros y detección de errores
* **Prompts:** *"he cambiado un poco WM_WS_M.py, dime si cumple lo pedido"*; *"mira este WM_WS_E.py"*; *"quiero saber si de mi parte está todo correcto"*.
* **Resultado:** revisión del comportamiento de Monitor y Engine. Se detectó que `WM_WS_E.py` tenía un error al contener una copia del Monitor, que faltaban `WM_Registry/Dockerfile` y `requirements.txt`, y que `test_seguridad.py` estaba vacío, procediendo a corregirlos.

### 2.3. Dudas para entender el código y herramientas
* **Prompts:** consultas sobre el funcionamiento de cada módulo de la práctica; *"explícame Fernet"*, *"de forma más básica"*; *"qué es CI/CD"*, *"¿es un archivo nuevo?"*, *"¿es necesario al 100 %?"*; duda sobre el aviso de Pylance *"Import 'database' could not be resolved"*.
* **Resultado:** explicaciones utilizadas para comprender cada parte de cara a la defensa. Se aclaró que el aviso de Pylance es únicamente estático (el test añade `WM_Central` dinámicamente al `sys.path`).

### 2.4. Dudas sobre la alineación con la teoría (PDFs de Seguridad, Tiempo y Coordinación y DLT)
* **Consultas:** dudas sobre si los mecanismos empleados encajaban con los apuntes de teoría (por ejemplo, el uso de Fernet frente a los algoritmos vistos en clase) y comprobación de posibles contradicciones entre la teoría y el enunciado.
* **Resultado:**
  * Uso de **AES-256-GCM** en `common/crypto.py` en lugar de Fernet (aplicando AES y *nonce* de teoría, etiqueta GCM para integridad y marca de tiempo para protección contra repetición).
  * Uso de una **CA propia** en `certs/` para firmar el certificado X.509 del Registry (PKI de teoría).
  * **Auditoría encadenada con SHA-256** en `WM_Central/database/db.py` (cadena de hashes del tema DLT) y su verificación (opción 7 del menú y `GET /api/audit/verify`).
  * Confirmación de que no existía ninguna contradicción entre el enunciado y la teoría.

### 2.5. Comprobación de requisitos frente a la guía de corrección
* **Consultas:** revisión de los apartados de la guía de corrección frente al enunciado para asegurar que no quedaba ningún caso límite sin contemplar.
* **Resultado:** verificación de aspectos clave como los tokens caducables en el Registry (`TOKEN_TTL`, `expires_at`, error `Token expired` y renovación del alta), la gestión de incidencias de comunicación por clave distinta (`comm_error`) visible en Engine, Central, API y panel, y los mensajes de error esperados en Monitor y Engine.

### 2.6. Resolución de errores y pruebas en local con Docker
* **Prompts:** *"quiero probar el código, dime qué tengo que hacer paso a paso"*; consultas con los errores que fueron saliendo durante las pruebas (Docker Desktop apagado, fallos de `curl` con `schannel`, errores en `start.sh` por saltos de línea CRLF dentro de los contenedores, uso de `docker attach`).
* **Resultado:** resolución de los problemas de entorno (corrección de saltos de línea CRLF de los `.sh` con un `.gitattributes`) y comprobación paso a paso de certificados, `docker compose`, alta, autenticación, riego cifrado, revocación, auditoría y caídas.
* **Comprobación:** ejecución en local observando el funcionamiento en las consolas de Central, Monitor y Engine.

### 2.7. Dudas conceptuales y preparación para la defensa
* **Prompts:** *"explícame lo nuevo como si no supiera nada"*; dudas sobre certificados (`ca.pem`, `cert.pem`, `key.pem`, `ca-key.pem`), tokens, clave simétrica y asimétrica, TLS/HTTPS, AES-GCM, despliegue en AWS y el flujo de datos del código.
* **Resultado:** aclaraciones conceptuales utilizadas para entender en detalle cómo interactúa cada pieza del sistema de cara a la defensa.

### 2.8. Revisión final de casos límite y pruebas
* **Prompts:** *"te paso lo último que tenemos, dime si cumple todo lo de la guía de corrección"*; *"qué tenemos que arreglar"*.
* **Resultado:** detección de detalles finales a pulir en Central, Registry y Frontend (comprobación de `expires_at` en el `verify`, `token_expires_at` en la API, control de `/api/weather-status` cuando OpenWeather no responde, bloqueo de activación y riego de una WS con clave revocada y su visualización en la interfaz).
* **Comprobación:** `test_seguridad.py` (74 comprobaciones) y tests del Frontend.

### Verificación de Héctor
* Ejecución del test de seguridad (74 comprobaciones correctas).
* Lectura de cada fichero modificado y de su diff.
* Pruebas manuales en local con Docker (punto 2.6).
* Pendiente de comprobar en el despliegue real: AWS y los dos PCs del laboratorio.

## 3. Verificación conjunta
* **Test de seguridad:** `python tests/test_seguridad.py` (74 comprobaciones).
* **Tests del Front y protocolo:** `npm test` y `tests/test_protocol.py`.
* **Prueba completa en local con Docker:** `docker compose --profile local up` (alta, autenticación, riego cifrado, revocación, auditoría y caídas).
* **Pendiente:** despliegue real en AWS y en los dos PCs del laboratorio.