"""Guarda el token de Google cifrado, para que no quede legible en la base ni en backups.

La clave sale de LEX_SECRET_KEY: si cambia, hay que volver a conectar la cuenta.
"""

import base64
import hashlib

from Cryptodome.Cipher import AES  # viene con pyzipper
from django.conf import settings


def _clave():
    return hashlib.sha256(f"google-token:{settings.SECRET_KEY}".encode()).digest()


def cifrar(texto):
    cifrador = AES.new(_clave(), AES.MODE_GCM)
    datos, sello = cifrador.encrypt_and_digest(texto.encode())
    return base64.b64encode(cifrador.nonce + sello + datos).decode()


def descifrar(valor):
    """Lanza ValueError si no se puede leer."""
    crudo = base64.b64decode(valor)
    cifrador = AES.new(_clave(), AES.MODE_GCM, nonce=crudo[:16])
    return cifrador.decrypt_and_verify(crudo[32:], crudo[16:32]).decode()
