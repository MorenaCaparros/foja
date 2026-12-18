"""Actualiza solo el valor del JUS (Ley 14.967) leyendo la página de la SCBA.

La página lista, por cada fecha, dos valores: el JUS de la Ley 14.967 y el del decreto-ley
8904/77, más bajo. Se toma el mayor de cada fecha. Por las dudas, un valor que sale muy
lejos del anterior no se carga solo: queda para revisar a mano.

La UMA (CSJN) no tiene una página oficial estable: se actualiza subiendo la resolución o a mano.
"""

import logging
import re
import urllib.request
from datetime import date, timedelta
from decimal import Decimal
from html import unescape

from django.core.cache import cache

from .models import ValorOficial

log = logging.getLogger(__name__)

URL_JUS = "https://www.scba.gov.ar/paginas.asp?id=41320"
CADA = timedelta(hours=12)
MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
MESES["setiembre"] = 9
PATRON = re.compile(
    r"A partir del 1\s*[º°o]?\s*(?:de\s+)?([a-záéíóú]+)\s+de\s+(\d{4})\s*:\s*\$\s*([\d.]+)", re.I,
)


def leer_jus(html):
    """Devuelve {fecha: pesos} con el JUS de la Ley 14.967 (el mayor de cada fecha)."""
    texto = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))
    valores = {}
    for mes, anio, numero in PATRON.findall(texto):
        if mes.lower() not in MESES:
            continue
        fecha = date(int(anio), MESES[mes.lower()], 1)
        pesos = Decimal(numero.replace(".", ""))
        valores[fecha] = max(pesos, valores.get(fecha, Decimal(0)))
    return valores


def actualizar_jus(traer=None):
    """Agrega los valores nuevos. Devuelve la lista de fechas agregadas."""
    traer = traer or (lambda: urllib.request.urlopen(URL_JUS, timeout=20).read().decode("latin-1"))
    leidos = leer_jus(traer())
    ultimo = ValorOficial.objects.filter(unidad="JUS").first()
    agregados = []
    for fecha, pesos in sorted(leidos.items()):
        if ultimo and fecha <= ultimo.vigente_desde:
            continue
        referencia = ultimo.pesos if ultimo else pesos
        if not (referencia * Decimal("0.9") <= pesos <= referencia * Decimal("1.5")):
            log.warning("JUS %s: $%s muy distinto del anterior ($%s); no se carga solo.", fecha, pesos, referencia)
            continue
        ultimo = ValorOficial.objects.create(
            unidad="JUS", vigente_desde=fecha, pesos=pesos,
            norma="Publicado por la SCBA (carga automática)", url=URL_JUS,
        )
        agregados.append(fecha)
    return agregados


def revisar_si_toca():
    """Desde la tarea programada: a lo sumo cada 12 horas, y sin romper nada si falla."""
    if not cache.add("jus-revisado", True, int(CADA.total_seconds())):
        return []
    try:
        return actualizar_jus()
    except Exception:  # noqa: BLE001 - la página puede no estar: se reintenta en 12 horas
        log.warning("No se pudo leer el JUS de la SCBA.")
        return []
