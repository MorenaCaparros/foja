"""Carga feriados nacionales como días inhábiles.

Fuente oficial: el archivo de datos que usa https://www.argentina.gob.ar/feriados.
No incluye ferias judiciales ni asuetos de la Suprema Corte: esos se cargan a mano.
"""

import json
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from django.db import transaction

from auditoria import registro

from .models import DiaInhabil

URL = "https://www.argentina.gob.ar/sites/default/files/holidays-{anio}-es.json"
OFICIAL, PROVISORIO, FERIA = "oficial", "provisorio", "feria"
PROVINCIA = "Provincia de Buenos Aires"
# "no_laborable" son conmemoraciones religiosas o de comunidades: no se importan.
TIPOS = {"inamovible": False, "trasladable": False, "turistico": True}
MINIMO_ESPERADO = 10


class ErrorFeriados(Exception):
    pass


def descargar(anio):
    pedido = urllib.request.Request(URL.format(anio=anio), headers={"User-Agent": "gestion-estudio"})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ErrorFeriados(f"El calendario oficial {anio} todavía no está publicado.") from error
        raise ErrorFeriados(f"El sitio oficial respondió con error {error.code}.") from error
    except (OSError, ValueError) as error:
        raise ErrorFeriados(f"No se pudo leer el calendario oficial: {error}") from error


def interpretar(datos, anio):
    """Devuelve [(fecha, motivo, a_confirmar)] a partir del archivo oficial."""
    dias = {}
    try:
        for elemento in datos["mainEntity"]["itemListElement"]:
            item = elemento["item"]
            tipo = item["additionalProperty"]["value"]
            if tipo not in TIPOS or item["location"]["name"] != "Argentina":
                continue
            fecha = date.fromisoformat(item["startDate"])
            if fecha.year != anio:
                continue
            # Si una fecha figura dos veces, gana el feriado por sobre el turístico.
            if fecha not in dias or dias[fecha][1]:
                dias[fecha] = (item["name"][:200], TIPOS[tipo])
    except (KeyError, TypeError, ValueError) as error:
        raise ErrorFeriados("El archivo oficial cambió de formato: no se importó nada.") from error
    if len(dias) < MINIMO_ESPERADO:
        raise ErrorFeriados(f"Solo se encontraron {len(dias)} feriados: no se importó nada.")
    return [(fecha, motivo, dudoso) for fecha, (motivo, dudoso) in sorted(dias.items())]


def provisorios(anio):
    ruta = Path(__file__).parent / "datos" / f"feriados-{anio}-provisorio.json"
    if not ruta.exists():
        raise ErrorFeriados(f"No hay una lista provisoria para {anio}.")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return [(date.fromisoformat(f), motivo, True) for f, motivo in datos["dias"]]


@transaction.atomic
def guardar(anio, dias, origen):
    """Reemplaza lo importado antes para ese año. Lo cargado a mano no se toca."""
    importados = DiaInhabil.objects.filter(
        desde__year=anio, origen__in=[OFICIAL, PROVISORIO],
    )
    if origen == PROVISORIO and importados.filter(origen=OFICIAL).exists():
        raise ErrorFeriados(f"Ya está cargado el calendario oficial {anio}.")
    # Se anota una sola línea por importación, no cada feriado.
    with registro.sin_registrar():
        importados.delete()
    a_mano = set(
        DiaInhabil.objects.filter(
            origen="", departamento_judicial="", desde__year=anio,
        ).values_list("desde", "hasta")
    )
    nuevos = [
        DiaInhabil(
            tipo=DiaInhabil.Tipo.FERIADO, desde=fecha, hasta=fecha, motivo=motivo,
            a_confirmar=dudoso, origen=origen,
        )
        for fecha, motivo, dudoso in dias if (fecha, fecha) not in a_mano
    ]
    DiaInhabil.objects.bulk_create(nuevos)
    if registro.en_un_pedido():
        registro.anotar(
            "cambio", "agenda.diainhabil",
            f"calendario {origen} {anio}: quedaron {len(nuevos)} feriados importados",
        )
    return len(nuevos)


@transaction.atomic
def cargar_ferias(anio):
    """Suma las ferias sugeridas del año, a confirmar. No repite ni pisa las existentes."""
    ruta = Path(__file__).parent / "datos" / f"ferias-{anio}.json"
    if not ruta.exists():
        return 0
    cantidad = 0
    for desde, hasta, motivo in json.loads(ruta.read_text(encoding="utf-8"))["dias"]:
        desde, hasta = date.fromisoformat(desde), date.fromisoformat(hasta)
        ya_hay = DiaInhabil.objects.filter(
            tipo=DiaInhabil.Tipo.FERIA, desde__lte=hasta, hasta__gte=desde,
            jurisdiccion__in=["", PROVINCIA],
        )
        if not ya_hay.exists():
            DiaInhabil.objects.create(
                tipo=DiaInhabil.Tipo.FERIA, desde=desde, hasta=hasta, motivo=motivo,
                jurisdiccion=PROVINCIA, a_confirmar=True, origen=FERIA,
            )
            cantidad += 1
    return cantidad


def importar(anio):
    """Trae el calendario oficial; si no se puede, la lista provisoria."""
    try:
        cantidad = guardar(anio, interpretar(descargar(anio), anio), OFICIAL)
        mensaje = f"{cantidad} días cargados del calendario oficial {anio}."
    except ErrorFeriados as error:
        try:
            cantidad = guardar(anio, provisorios(anio), PROVISORIO)
        except ErrorFeriados:
            raise error
        mensaje = f"{error} Se cargaron {cantidad} días provisorios, a confirmar."
    ferias = cargar_ferias(anio)
    if ferias:
        mensaje += f" Además, {ferias} ferias judiciales sugeridas, a confirmar."
    return mensaje
