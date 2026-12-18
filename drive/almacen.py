"""Dónde se guardan los archivos subidos.

Con LEX_ARCHIVOS_EN_DRIVE (la web), los adjuntos de causas y personas van al Google Drive
del estudio y en la base queda "drive/<id>/<nombre>". Lo demás, y todo en la PC del
estudio, sigue en el disco como siempre.
"""

import mimetypes
import re
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage

from estudios import actual

from . import servicio
from .models import CarpetaDrive

# La ruta que arman ruta_documento y ruta_de_persona: tipo, estudio y causa o persona.
RUTA = re.compile(r"^(documentos|personas)/e(\d+)/(\d+)/")
PREFIJO = "drive/"
NO_VALIDOS = re.compile(r"[\\/\x00-\x1f]")


def _id(nombre):
    return nombre[len(PREFIJO):].split("/", 1)[0]


class Almacen(FileSystemStorage):
    def _save(self, name, content):
        ruta = RUTA.match(name.replace("\\", "/"))
        if not (settings.LEX_ARCHIVOS_EN_DRIVE and ruta):
            return super()._save(name, content)
        carpeta, estudio_id, objeto_id = ruta.groups()
        if int(estudio_id) != actual.actual_id():
            raise ValueError("Se intentó guardar un archivo en el Drive de otro estudio.")
        original = Path(getattr(content, "name", "") or name).name
        # El nombre tal cual lo subieron (con espacios y acentos), sin barras ni caracteres de control.
        nombre = NO_VALIDOS.sub("_", original).strip(" .")[:150] or "archivo"
        if hasattr(content, "seek"):
            content.seek(0)
        datos = content.read()
        mime = getattr(content, "content_type", None) or mimetypes.guess_type(nombre)[0] or "application/octet-stream"
        tipo = CarpetaDrive.Tipo.CAUSA if carpeta == "documentos" else CarpetaDrive.Tipo.PERSONA
        archivo_id = servicio.subir(tipo, int(objeto_id), nombre, datos, mime)
        return f"{PREFIJO}{archivo_id}/{nombre}"

    def _open(self, name, mode="rb"):
        if not name.startswith(PREFIJO):
            return super()._open(name, mode)
        return ContentFile(servicio.bajar(_id(name)), name=Path(name).name)

    def delete(self, name):
        if name and name.startswith(PREFIJO):
            servicio.a_la_papelera(_id(name))
            return
        super().delete(name)

    def exists(self, name):
        if name.startswith(PREFIJO):
            return True
        return super().exists(name)

    def size(self, name):
        if name.startswith(PREFIJO):
            return len(servicio.bajar(_id(name)))
        return super().size(name)

    def path(self, name):
        if name.startswith(PREFIJO):
            raise NotImplementedError("El archivo está en Google Drive, no en el disco.")
        return super().path(name)
