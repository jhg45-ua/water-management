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

ahora = datetime.datetime.now(datetime.timezone.utc)


def guardar(nombre_fichero, objeto_pem):
    with open(os.path.join(carpeta, nombre_fichero), "wb") as f:
        f.write(objeto_pem)


def pem_clave(clave):
    return clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())


# PKI (tema Seguridad): una Autoridad de Certificación (CA) firma el certificado X.509 del Registry.
# Las estaciones solo necesitan confiar en la CA (ca.pem).
nombre_ca = x509.Name([
    x509.NameAttribute(NameOID.COUNTRY_NAME, "ES"),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Universidad de Alicante"),
    x509.NameAttribute(NameOID.COMMON_NAME, "WM_CA"),
])
clave_ca = rsa.generate_private_key(public_exponent=65537, key_size=2048)
cert_ca = (
    x509.CertificateBuilder()
    .subject_name(nombre_ca)
    .issuer_name(nombre_ca)  # la CA raíz se firma a sí misma
    .public_key(clave_ca.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(ahora - datetime.timedelta(minutes=5))
    .not_valid_after(ahora + datetime.timedelta(days=365))
    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
    .add_extension(x509.SubjectKeyIdentifier.from_public_key(clave_ca.public_key()), critical=False)
    .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                 key_encipherment=False, data_encipherment=False, key_agreement=False,
                                 encipher_only=False, decipher_only=False), critical=True)
    .sign(clave_ca, hashes.SHA256())
)

# Certificado del servidor Registry, firmado con la clave privada de la CA
clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
certificado = (
    x509.CertificateBuilder()
    .subject_name(x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ES"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Universidad de Alicante"),
        x509.NameAttribute(NameOID.COMMON_NAME, "WM_Registry"),
    ]))
    .issuer_name(nombre_ca)
    .public_key(clave.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(ahora - datetime.timedelta(minutes=5))
    .not_valid_after(ahora + datetime.timedelta(days=365))
    .add_extension(x509.SubjectAlternativeName(nombres), critical=False)
    .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(clave_ca.public_key()), critical=False)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    .sign(clave_ca, hashes.SHA256())
)

guardar("ca-key.pem", pem_clave(clave_ca))
guardar("ca.pem", cert_ca.public_bytes(serialization.Encoding.PEM))
guardar("key.pem", pem_clave(clave))
guardar("cert.pem", certificado.public_bytes(serialization.Encoding.PEM))

print(f"CA y certificado del Registry creados para: {host} (válidos 365 días)")
print("  certs/ca.pem       -> se copia a los PCs de las estaciones (la CA en la que confían)")
print("  certs/cert.pem     -> certificado del Registry, firmado por la CA (solo servidor)")
print("  certs/key.pem      -> clave privada del Registry (solo servidor)")
print("  certs/ca-key.pem   -> clave privada de la CA (solo servidor, NO copiar)")