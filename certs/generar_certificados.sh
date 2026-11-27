set -e
cd "$(dirname "${BASH_SOURCE[0]}")"

HOST="${1:-localhost}"

if [[ "$HOST" =~ ^[0-9.]+$ ]]; then
    SAN="subjectAltName=DNS:localhost,DNS:registry,IP:127.0.0.1,IP:$HOST"
else
    SAN="subjectAltName=DNS:localhost,DNS:registry,IP:127.0.0.1,DNS:$HOST"
fi

openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout key.pem -out cert.pem \
    -subj "/C=ES/O=Universidad de Alicante/CN=WM_Registry" \
    -addext "$SAN" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,digitalSignature,keyCertSign,keyEncipherment" \
    -addext "extendedKeyUsage=serverAuth"

chmod 600 key.pem
echo "Certificado creado para: $HOST"
openssl x509 -in cert.pem -noout -subject -enddate -ext subjectAltName
