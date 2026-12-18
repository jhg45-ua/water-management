set -e
cd "$(dirname "${BASH_SOURCE[0]}")"

HOST="${1:-localhost}"

if [[ "$HOST" =~ ^[0-9.]+$ ]]; then
    SAN="subjectAltName=DNS:localhost,DNS:registry,DNS:central,IP:127.0.0.1,IP:$HOST"
else
    SAN="subjectAltName=DNS:localhost,DNS:registry,DNS:central,IP:127.0.0.1,DNS:$HOST"
fi

# 1) Autoridad de Certificación (CA) propia
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout ca-key.pem -out ca.pem \
    -subj "/C=ES/O=Universidad de Alicante/CN=WM_CA" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign"

# 2) Certificado del Registry: petición (CSR) firmada por la CA
openssl req -newkey rsa:2048 -nodes -keyout key.pem -out registry.csr \
    -subj "/C=ES/O=Universidad de Alicante/CN=WM_Registry"
printf "%s\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n" "$SAN" > registry.ext
openssl x509 -req -in registry.csr -CA ca.pem -CAkey ca-key.pem -CAcreateserial \
    -days 365 -out cert.pem -extfile registry.ext
rm -f registry.csr registry.ext ca.srl

chmod 600 key.pem ca-key.pem
echo "CA y certificado creados para: $HOST"
echo "  ca.pem -> se copia a los PCs de las estaciones; key.pem y ca-key.pem solo en el servidor"
openssl verify -CAfile ca.pem cert.pem