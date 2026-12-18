"""Verificación en dos pasos con códigos de una aplicación del teléfono (TOTP, RFC 6238).

No necesita internet: el teléfono y la PC calculan el mismo código a partir de una clave
compartida y de la hora. Por eso la hora de los dos tiene que estar bien.
"""

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import quote, urlencode

from django.db import transaction

from .models import Usuario

SEGUNDOS = 30
DIGITOS = 6
MARGEN = 1  # períodos de diferencia que se toleran entre los dos relojes
RECUPERACION = 8
NOMBRE = "Foja"
# Sin letras ni números que se confundan al copiarlos a mano.
LETRAS = "abcdefghjkmnpqrstuvwxyz23456789"


def nuevo_secreto():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def codigo(secreto, paso):
    resumen = hmac.new(
        base64.b32decode(secreto), paso.to_bytes(8, "big"), hashlib.sha1,
    ).digest()
    desde = resumen[-1] & 0x0F
    numero = int.from_bytes(resumen[desde:desde + 4], "big") & 0x7FFFFFFF
    return str(numero % 10**DIGITOS).zfill(DIGITOS)


def paso_actual(ahora=None):
    return int((time.time() if ahora is None else ahora) // SEGUNDOS)


def _limpiar(texto):
    return "".join(c for c in str(texto).lower() if c.isascii() and c.isalnum())


def verificar(secreto, ingresado, usado=0, ahora=None):
    """El período al que corresponde el código, o None. Un período ya usado no sirve."""
    ingresado = _limpiar(ingresado)
    if len(ingresado) != DIGITOS or not ingresado.isdigit():
        return None
    actual = paso_actual(ahora)
    for paso in range(actual - MARGEN, actual + MARGEN + 1):
        if paso > usado and hmac.compare_digest(codigo(secreto, paso), ingresado):
            return paso
    return None


def _huella(texto):
    # Los códigos son largos y al azar: alcanza con un resumen simple.
    return hashlib.sha256(_limpiar(texto).encode("ascii")).hexdigest()


def activar(usuario, secreto, paso):
    """Deja el segundo paso encendido y devuelve los códigos de recuperación (una sola vez)."""
    codigos = [
        "-".join("".join(secrets.choice(LETRAS) for _ in range(4)) for _ in range(4))
        for _ in range(RECUPERACION)
    ]
    usuario.segundo_activo = True
    usuario.segundo_secreto = secreto
    usuario.segundo_ultimo_paso = paso
    usuario.segundo_recuperacion = [_huella(c) for c in codigos]
    usuario.save(update_fields=_CAMPOS)
    return codigos


def quitar(usuario):
    usuario.segundo_activo = False
    usuario.segundo_secreto = ""
    usuario.segundo_ultimo_paso = 0
    usuario.segundo_recuperacion = []
    usuario.save(update_fields=_CAMPOS)


_CAMPOS = [
    "segundo_activo", "segundo_secreto", "segundo_ultimo_paso", "segundo_recuperacion",
]


def usar(usuario_id, ingresado, ahora=None):
    """Comprueba y gasta un código: "aplicacion", "recuperacion" o None."""
    with transaction.atomic():
        usuario = Usuario.objects.select_for_update().get(pk=usuario_id)
        if not usuario.segundo_activo:
            return None
        paso = verificar(
            usuario.segundo_secreto, ingresado, usuario.segundo_ultimo_paso, ahora,
        )
        if paso is not None:
            # Solo avanza: el mismo código no entra dos veces ni con dos pedidos a la vez.
            avanzo = Usuario.objects.filter(
                pk=usuario.pk, segundo_ultimo_paso__lt=paso,
            ).update(segundo_ultimo_paso=paso)
            return "aplicacion" if avanzo else None
        huella = _huella(ingresado)
        if huella in usuario.segundo_recuperacion:
            usuario.segundo_recuperacion.remove(huella)
            usuario.save(update_fields=["segundo_recuperacion"])
            return "recuperacion"
    return None


def direccion(secreto, cuenta):
    """La dirección que entienden las aplicaciones de códigos."""
    datos = urlencode({"secret": secreto, "issuer": NOMBRE}, quote_via=quote)
    return f"otpauth://totp/{quote(f'{NOMBRE}:{cuenta}')}?{datos}"


def agrupado(secreto):
    return " ".join(secreto[i:i + 4] for i in range(0, len(secreto), 4))
