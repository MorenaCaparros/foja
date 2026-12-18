"""Ingresar con Google (OpenID Connect), con el mismo cliente que Google Calendar.

Solo pide nombre y correo. El dato de identidad llega directo desde Google por una conexión
cifrada al canjear el código, así que alcanza con revisar para quién es, quién lo emitió,
que no esté vencido y que traiga el número de un solo uso que mandamos.
Referencia: https://developers.google.com/identity/openid-connect/openid-connect
"""

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

from django.conf import settings

from agenda.google import cliente

ALCANCE = "openid email profile"
EMISORES = {"accounts.google.com", "https://accounts.google.com"}


def disponible():
    # En la PC instalada el cliente de Google es "de escritorio" y no sirve para ingresar.
    return bool(settings.LEX_GOOGLE_CLIENT_ID) and not settings.LEX_DEMO and not settings.LEX_INSTALADO


def nuevo_pedido(redireccion):
    """Devuelve (url, guardar): lo segundo queda en la sesión hasta que Google vuelve."""
    estado, verificador, unico = (secrets.token_urlsafe(n) for n in (24, 64, 24))
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest())
    parametros = {
        "client_id": settings.LEX_GOOGLE_CLIENT_ID, "redirect_uri": redireccion,
        "response_type": "code", "scope": ALCANCE, "state": estado, "nonce": unico,
        "code_challenge": desafio.decode().rstrip("="), "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    guardar = {"estado": estado, "verificador": verificador, "unico": unico, "redireccion": redireccion}
    return f"{cliente.URL_AUTORIZAR}?{urlencode(parametros)}", guardar


def _contenido(id_token):
    try:
        parte = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(parte + "=" * (-len(parte) % 4)))
    except (IndexError, ValueError, AttributeError) as error:
        raise cliente.ErrorGoogle("Google respondió algo inesperado.") from error


def identidad(codigo, guardado, transporte=cliente.pedir):
    """Canjea el código y devuelve {sub, email, nombre, apellido} de una cuenta confirmada."""
    respuesta = cliente._pedir_token({
        "grant_type": "authorization_code", "code": codigo,
        "code_verifier": guardado["verificador"], "redirect_uri": guardado["redireccion"],
    }, transporte)
    datos = _contenido(respuesta.get("id_token", ""))
    valido = (
        datos.get("aud") == settings.LEX_GOOGLE_CLIENT_ID
        and datos.get("iss") in EMISORES
        and float(datos.get("exp", 0)) > time.time()
        and secrets.compare_digest(str(datos.get("nonce", "")), guardado["unico"])
        and datos.get("sub")
    )
    if not valido:
        raise cliente.ErrorGoogle("No se pudo comprobar la cuenta de Google. Probá de nuevo.")
    if not datos.get("email") or datos.get("email_verified") is not True:
        raise cliente.ErrorGoogle("Esa cuenta de Google no tiene el correo confirmado.")
    return {
        "sub": str(datos["sub"]), "email": datos["email"].strip().lower(),
        "nombre": (datos.get("given_name") or "")[:150],
        "apellido": (datos.get("family_name") or "")[:150],
    }
