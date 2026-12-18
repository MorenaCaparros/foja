"""Anota en un archivo lo que pasa cuando el sistema corre sin ventana."""

import logging
from logging.handlers import RotatingFileHandler

from django.conf import settings

_puesto = None


def carpeta():
    return settings.LEX_DATOS / "registro"


def a_archivo(nombre="servidor.log"):
    global _puesto
    if _puesto:
        return
    carpeta().mkdir(parents=True, exist_ok=True)
    # delay: no abre el archivo hasta que haya algo que anotar.
    _puesto = RotatingFileHandler(
        carpeta() / nombre, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True,
    )
    _puesto.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(_puesto)
    for registrador in ("instalacion", "waitress"):
        logging.getLogger(registrador).setLevel(logging.INFO)
