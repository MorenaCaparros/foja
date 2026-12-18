"""Lo mínimo de la API de Google que usa el sistema: autorización y un calendario.

Referencias: https://developers.google.com/identity/protocols/oauth2/native-app y
https://developers.google.com/workspace/calendar/api/guides/sync
"""

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode

from django.conf import settings

# Permiso mínimo: solo calendarios creados por esta aplicación.
ALCANCE = "https://www.googleapis.com/auth/calendar.app.created"
URL_AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"


class ErrorGoogle(Exception):
    def __init__(self, mensaje, estado=0, codigo=""):
        super().__init__(mensaje)
        self.estado, self.codigo = estado, codigo


def pedir(metodo, url, cabeceras=None, cuerpo=None):
    """Hace el pedido HTTP y devuelve (estado, datos)."""
    pedido = urllib.request.Request(url, data=cuerpo, headers=cabeceras or {}, method=metodo)
    try:
        with urllib.request.urlopen(pedido, timeout=30) as respuesta:
            contenido = respuesta.read()
            return respuesta.status, json.loads(contenido) if contenido else {}
    except urllib.error.HTTPError as error:
        try:
            datos = json.loads(error.read())
        except ValueError:
            datos = {}
        return error.code, datos
    except (OSError, ValueError) as error:
        raise ErrorGoogle("Sin conexión con Google.") from error


def nuevo_pedido_de_permiso(redireccion, alcance=ALCANCE):
    """Devuelve (url, estado, verificador) para enviar a la persona a autorizar."""
    estado, verificador = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest())
    parametros = {
        "client_id": settings.LEX_GOOGLE_CLIENT_ID, "redirect_uri": redireccion,
        "response_type": "code", "scope": alcance, "access_type": "offline", "prompt": "consent",
        "state": estado, "code_challenge": desafio.decode().rstrip("="),
        "code_challenge_method": "S256",
    }
    return f"{URL_AUTORIZAR}?{urlencode(parametros)}", estado, verificador


def _pedir_token(datos, transporte):
    datos = {
        "client_id": settings.LEX_GOOGLE_CLIENT_ID,
        "client_secret": settings.LEX_GOOGLE_CLIENT_SECRET, **datos,
    }
    estado, respuesta = transporte(
        "POST", URL_TOKEN, {"Content-Type": "application/x-www-form-urlencoded"},
        urlencode(datos).encode(),
    )
    if estado != 200:
        codigo = str(respuesta.get("error", ""))
        raise ErrorGoogle(f"Google rechazó la autorización ({codigo or estado}).", estado, codigo)
    return respuesta


def canjear_codigo(codigo, verificador, redireccion, transporte=pedir, alcance=ALCANCE):
    """Cambia el código de autorización por el token que se guarda."""
    respuesta = _pedir_token({
        "grant_type": "authorization_code", "code": codigo,
        "code_verifier": verificador, "redirect_uri": redireccion,
    }, transporte)
    if alcance not in respuesta.get("scope", "").split() or not respuesta.get("refresh_token"):
        que = "de calendario" if alcance == ALCANCE else "de Google Drive"
        raise ErrorGoogle(f"No se concedió el permiso {que}. Volvé a intentar y aceptalo.")
    return respuesta["refresh_token"]


class Cliente:
    def __init__(self, token_permanente, transporte=pedir):
        self.token_permanente = token_permanente
        self.transporte = transporte
        self._acceso = None

    def _api(self, metodo, ruta, parametros=None, cuerpo=None):
        if self._acceso is None:
            self._acceso = _pedir_token(
                {"grant_type": "refresh_token", "refresh_token": self.token_permanente},
                self.transporte,
            )["access_token"]
        url = f"{API}{ruta}" + (f"?{urlencode(parametros)}" if parametros else "")
        cabeceras = {"Authorization": f"Bearer {self._acceso}"}
        if cuerpo is not None:
            cabeceras["Content-Type"] = "application/json"
            cuerpo = json.dumps(cuerpo).encode()
        estado, datos = self.transporte(metodo, url, cabeceras, cuerpo)
        if estado >= 300:
            detalle = datos.get("error", {})
            mensaje = detalle.get("message", "") if isinstance(detalle, dict) else str(detalle)
            raise ErrorGoogle(f"Google respondió {estado}. {mensaje}".strip(), estado)
        return datos

    def crear_calendario(self, nombre):
        datos = {"summary": nombre, "timeZone": settings.TIME_ZONE}
        return self._api("POST", "/calendars", cuerpo=datos)["id"]

    def _eventos(self, calendario, evento=""):
        ruta = f"/calendars/{quote(calendario, safe='')}/events"
        return f"{ruta}/{quote(evento, safe='')}" if evento else ruta

    def listar(self, calendario, sync_token="", pagina=""):
        parametros = {"showDeleted": "true", "maxResults": 250}
        if sync_token:
            parametros["syncToken"] = sync_token
        if pagina:
            parametros["pageToken"] = pagina
        return self._api("GET", self._eventos(calendario), parametros)

    def insertar(self, calendario, cuerpo):
        return self._api("POST", self._eventos(calendario), cuerpo=cuerpo)

    def modificar(self, calendario, evento, cuerpo):
        # PATCH conserva lo que se agregó en Google, como los invitados.
        return self._api("PATCH", self._eventos(calendario, evento), cuerpo=cuerpo)

    def borrar(self, calendario, evento):
        self._api("DELETE", self._eventos(calendario, evento))
