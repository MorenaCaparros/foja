"""Departamentos judiciales y organismos de la Provincia de Buenos Aires, precargados.

Sale de la Guía Judicial de la SCBA (ver organismos_pba.json, con fuentes y fecha). Es una
ayuda para elegir: siempre se puede escribir otro organismo a mano.
"""

import json
from functools import lru_cache
from pathlib import Path

ARCHIVO = Path(__file__).with_name("organismos_pba.json")


@lru_cache(maxsize=1)
def catalogo():
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def departamentos():
    return [d["nombre"] for d in catalogo()["departamentos"]]


def para_elegir():
    """Lo que necesita la pantalla: departamentos y, por departamento y fuero, los organismos."""
    datos = catalogo()
    generales = {}
    for g in datos["generales"]:
        nombres = [g["nombre"]] + [f"{g['nombre']} – {s}" for s in g["salas"]]
        generales.setdefault(g["fuero"], []).extend(nombres)
    return {
        "departamentos": departamentos(),
        "organismos": {d["nombre"]: d["organismos"] for d in datos["departamentos"]},
        "generales": generales,
        "actualizado": datos["actualizado"],
    }
