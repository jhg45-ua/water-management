from cryptography.fernet import Fernet, InvalidToken


def nueva_clave():
    # Clave Fernet nueva (texto base64 URL-safe): la que Central genera para cada WS al autenticarse
    return Fernet.generate_key().decode()



def cifrar(texto, clave):
    return Fernet(clave.encode()).encrypt(texto.encode()).decode()



