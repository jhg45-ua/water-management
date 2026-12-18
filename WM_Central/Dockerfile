# Se construye desde la RAÍZ del repositorio:  docker build -f WM_Central/Dockerfile -t wm-central .
FROM python:3.11-slim

WORKDIR /app

COPY WM_Central/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common ./common
COPY WM_Central ./WM_Central

# La BD se guarda en /data (en Railway, montar ahí un volumen)
RUN mkdir -p /data
ENV KAFKA_SERVERS=kafka:19092
ENV DB_PATH=/data/wm.db
ENV PORT=8080
ENV API_PORT=8001
ENV PROTO=lrc
# Registry (HTTPS) y su certificado: Central valida a las WS preguntándole
ENV REGISTRY_URL=https://registry:5001
ENV REGISTRY_CERT=/certs/ca.pem
# TLS para el servidor de sockets hacia los Monitores (WM_WS_M)
ENV CENTRAL_TLS=1
ENV CENTRAL_CERT=/certs/cert.pem
ENV CENTRAL_KEY=/certs/key.pem

WORKDIR /app/WM_Central

# 5000 = sockets de los Monitores, 8080 = panel web, 8001 = API interna para API_Central
EXPOSE 5000 8080 8001

CMD ["sh", "-c", "python -u WM_Central.py 5000 $KAFKA_SERVERS $DB_PATH $PROTO"]