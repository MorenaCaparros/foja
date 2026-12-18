"""Saca el texto de los adjuntos para poder buscar adentro. Todo ocurre en la PC servidor.

No reconoce imágenes: un PDF escaneado queda marcado como "sin texto".
"""

import io
import logging
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader

MAXIMO_CARACTERES = 1_000_000
MAXIMO_PAGINAS = 1000
MAXIMO_XML = 20 * 1024 * 1024

OK, SIN_TEXTO, NO_SOPORTADO, ERROR = "ok", "sin_texto", "no_soportado", "error"

# pypdf avisa por consola de cada rareza de un PDF; no aporta nada acá.
logging.getLogger("pypdf").setLevel(logging.CRITICAL)


def compactar(texto):
    return " ".join(texto.replace("\x00", " ").split())[:MAXIMO_CARACTERES]


def _pdf(archivo):
    lector = PdfReader(archivo)
    partes, largo = [], 0
    for numero, pagina in enumerate(lector.pages):
        if numero >= MAXIMO_PAGINAS or largo >= MAXIMO_CARACTERES:
            break
        texto = pagina.extract_text() or ""
        partes.append(texto)
        largo += len(texto)
    return "\n".join(partes)


def _xml_comprimido(archivo, interno, parrafo):
    """Texto de un .docx u .odt: son carpetas comprimidas con un XML adentro."""
    with zipfile.ZipFile(archivo) as comprimido:
        with comprimido.open(interno) as entrada:
            contenido = entrada.read(MAXIMO_XML + 1)
    # Se rechaza lo desmesurado y las definiciones de entidades.
    if len(contenido) > MAXIMO_XML or b"<!ENTITY" in contenido or b"<!DOCTYPE" in contenido:
        raise ValueError("XML no admitido")
    partes = []
    for elemento in ElementTree.fromstring(contenido).iter():
        if elemento.tag.rsplit("}", 1)[-1] in parrafo:
            partes.append("".join(elemento.itertext()))
    return "\n".join(partes)


def _plano(archivo):
    crudo = archivo.read(MAXIMO_CARACTERES * 4)
    try:
        return crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return crudo.decode("cp1252", errors="replace")


LECTORES = {
    ".pdf": _pdf,
    ".docx": lambda a: _xml_comprimido(a, "word/document.xml", {"p"}),
    ".odt": lambda a: _xml_comprimido(a, "content.xml", {"p", "h"}),
    ".txt": _plano,
    ".csv": _plano,
}


def extraer(archivo, nombre):
    """Devuelve (texto, estado). Nunca falla: un archivo raro no impide guardarlo."""
    lector = LECTORES.get(Path(nombre).suffix.lower())
    if lector is None:
        return "", NO_SOPORTADO
    try:
        texto = compactar(lector(io.BytesIO(archivo.read())))
    except Exception:  # un PDF dañado o cifrado puede fallar de muchas maneras
        return "", ERROR
    return (texto, OK) if texto else ("", SIN_TEXTO)


def texto_del_editor(contenido):
    """El texto de un escrito a partir de lo que guarda el editor."""
    operaciones = contenido.get("ops", []) if isinstance(contenido, dict) else []
    return compactar("".join(op.get("insert", "") for op in operaciones))
