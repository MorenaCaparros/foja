"""Lo mínimo de la API de Google Drive que usa Foja: carpetas, subir, bajar y la cuota.

Permiso `drive.file`: Foja solo ve los archivos y carpetas que crea ella misma, nunca el
resto del Drive del estudio. Referencia: https://developers.google.com/workspace/drive/api
"""

import json
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode

from agenda.google.cliente import ErrorGoogle, _pedir_token

ALCANCE = "https://www.googleapis.com/auth/drive.file"
API = "https://www.googleapis.com/drive/v3"
SUBIDA = "https://www.googleapis.com/upload/drive/v3/files"
CARPETA = "application/vnd.google-apps.folder"


def pedir(metodo, url, cabeceras=None, cuerpo=None):
    """Hace el pedido HTTP y devuelve (estado, cabeceras, contenido en bytes)."""
    pedido = urllib.request.Request(url, data=cuerpo, headers=cabeceras or {}, method=metodo)
    try:
        with urllib.request.urlopen(pedido, timeout=120) as respuesta:
            return respuesta.status, dict(respuesta.headers), respuesta.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers or {}), error.read()
    except (OSError, ValueError) as error:
        raise ErrorGoogle("Sin conexión con Google Drive.") from error


def _json(contenido):
    try:
        return json.loads(contenido) if contenido else {}
    except ValueError:
        return {}


class Drive:
    def __init__(self, token_permanente, transporte=pedir):
        self.token_permanente = token_permanente
        self.transporte = transporte
        self._acceso = None

    def _token_json(self, metodo, url, cabeceras, cuerpo):
        # _pedir_token espera un transporte que devuelve (estado, json).
        estado, _, contenido = self.transporte(metodo, url, cabeceras, cuerpo)
        return estado, _json(contenido)

    def _cabeceras(self, extra=None):
        if self._acceso is None:
            self._acceso = _pedir_token(
                {"grant_type": "refresh_token", "refresh_token": self.token_permanente},
                self._token_json,
            )["access_token"]
        return {"Authorization": f"Bearer {self._acceso}", **(extra or {})}

    def _api(self, metodo, url, parametros=None, cuerpo=None, crudo=False, cabeceras=None):
        url += f"?{urlencode(parametros)}" if parametros else ""
        extra = dict(cabeceras or {})
        if cuerpo is not None and not isinstance(cuerpo, bytes):
            extra["Content-Type"] = "application/json; charset=UTF-8"
            cuerpo = json.dumps(cuerpo).encode()
        estado, encabezados, contenido = self.transporte(metodo, url, self._cabeceras(extra), cuerpo)
        if estado >= 300:
            detalle = _json(contenido).get("error", {})
            mensaje = detalle.get("message", "") if isinstance(detalle, dict) else str(detalle)
            motivo = ""
            if isinstance(detalle, dict) and detalle.get("errors"):
                motivo = detalle["errors"][0].get("reason", "")
            raise ErrorGoogle(f"Google Drive respondió {estado}. {mensaje}".strip(), estado, motivo)
        return (encabezados, contenido) if crudo else _json(contenido)

    # --- Carpetas y archivos ---------------------------------------------------------

    def crear_carpeta(self, nombre, padre=None):
        datos = {"name": nombre, "mimeType": CARPETA}
        if padre:
            datos["parents"] = [padre]
        return self._api("POST", f"{API}/files", {"fields": "id"}, datos)["id"]

    def datos(self, archivo_id):
        """{"id", "name", "trashed"}; ErrorGoogle con estado 404 si ya no existe."""
        return self._api("GET", f"{API}/files/{quote(archivo_id, safe='')}", {"fields": "id,name,trashed,size"})

    def renombrar(self, archivo_id, nombre):
        self._api("PATCH", f"{API}/files/{quote(archivo_id, safe='')}", {"fields": "id"}, {"name": nombre})

    def a_la_papelera(self, archivo_id):
        # A la papelera de Drive, no borrado definitivo: se puede recuperar 30 días.
        self._api("PATCH", f"{API}/files/{quote(archivo_id, safe='')}", {"fields": "id"}, {"trashed": True})

    def subir(self, nombre, contenido, tipo, padre):
        """Sube con el método reanudable (sirve para cualquier tamaño). Devuelve el id."""
        encabezados, _ = self._api(
            "POST", SUBIDA, {"uploadType": "resumable", "fields": "id"},
            {"name": nombre, "parents": [padre]}, crudo=True,
            cabeceras={"X-Upload-Content-Type": tipo, "X-Upload-Content-Length": str(len(contenido))},
        )
        destino = next((v for k, v in encabezados.items() if k.lower() == "location"), "")
        if not destino.startswith(SUBIDA):
            raise ErrorGoogle("Google Drive no aceptó la subida.")
        return self._api("PUT", destino, cuerpo=contenido, cabeceras={"Content-Type": tipo})["id"]

    def bajar(self, archivo_id):
        _, contenido = self._api(
            "GET", f"{API}/files/{quote(archivo_id, safe='')}", {"alt": "media"}, crudo=True,
        )
        return contenido

    def cuota(self):
        """(usado, límite o None si es ilimitado, correo de la cuenta)."""
        datos = self._api("GET", f"{API}/about", {"fields": "storageQuota(limit,usage),user(emailAddress)"})
        cuota = datos.get("storageQuota", {})
        limite = int(cuota["limit"]) if cuota.get("limit") else None
        return int(cuota.get("usage") or 0), limite, datos.get("user", {}).get("emailAddress", "")
