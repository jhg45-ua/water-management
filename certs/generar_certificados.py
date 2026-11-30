# Requiere:  pip install cryptography

import datetime
import ipaddress
import os
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
carpeta = os.path.dirname(os.path.abspath(__file__))

# Nombres con los que se puede llamar al Registry; si no está aquí la dirección usada, el cliente rechaza el certificado
nombres = [x509.DNSName("localhost"), x509.DNSName("registry"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
try:
    nombres.append(x509.IPAddress(ipaddress.ip_address(host)))
except ValueError:
    nombres.append(x509.DNSName(host))

clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
nombre = x509.Name([
    x509.NameAttribute(NameOID.COUNTRY_NAME, "ES"),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Universidad de Alicante"),
    x509.NameAttribute(NameOID.COMMON_NAME, "WM_Registry"),
])
ahora = datetime.datetime.now(datetime.timezone.utc)

certificado = (
    x509.CertificateBuilder()
    .subject_name(nombre)
    .issuer_name(nombre)  # autofirmado: el emisor es él mismo
    .public_key(clave.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(ahora - datetime.timedelta(minutes=5))
    .not_valid_after(ahora + datetime.timedelta(days=365))
    .add_extension(x509.SubjectAlternativeName(nombres), critical=False)
    .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
    .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, key_cert_sign=True, content_commitment=False,
                                 data_encipherment=False, key_agreement=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    .sign(clave, hashes.SHA256())
)

with open(os.path.join(carpeta, "key.pem"), "wb") as f:
    f.write(clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))

with open(os.path.join(carpeta, "cert.pem"), "wb") as f:
    f.write(certificado.public_bytes(serialization.Encoding.PEM))

print(f"Certificado creado para: {host} (válido 365 días)")
print("  certs/cert.pem -> se copia a los PCs de las estaciones")
print("  certs/key.pem  -> solo en el servidor del Registry")
