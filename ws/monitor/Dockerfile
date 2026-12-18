# Se construye desde la RAÍZ del repositorio: docker build -f ws/monitor/Dockerfile -t ws-monitor .
FROM python:3.11-slim

WORKDIR /app
COPY ws/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common ./common
COPY ws/monitor ./ws/monitor
COPY ws/monitor/start.sh ./ws/monitor/start.sh
RUN chmod +x ws/monitor/start.sh

ENV PUERTO_ENGINE=6001
ENV CENTRAL_ADDR=central:5000
ENV ID_WS=WS-01
ENV LOCATION="Parque Central"
ENV PROTO=lrc
ENV REGISTRY_URL=https://registry:5001
ENV REGISTRY_CERT=/certs/ca.pem
ENV CENTRAL_TLS=1
ENV CENTRAL_CA=/certs/ca.pem
ENV CRED_DIR=/creds
ENV MODO_AUTO=1
EXPOSE 6001

ENTRYPOINT ["/bin/sh", "ws/monitor/start.sh"]