FROM python:3.11-slim

WORKDIR /app

COPY WM_Registry/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY WM_Registry ./WM_Registry

# La BD propia del Registry va en /data (volumen); los certificados se montan en /certs
RUN mkdir -p /data
ENV DB_PATH=/data/registry.db
ENV CERT_DIR=/certs
ENV PORT=5001

EXPOSE 5001

CMD ["python", "-u", "WM_Registry/WM_Registry.py"]