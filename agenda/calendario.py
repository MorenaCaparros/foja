"""Arma la grilla de un mes, de lunes a domingo."""

import calendar
from dataclasses import dataclass, field
from datetime import date

from django.utils import timezone

from .avisos import inhabiles

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre",
]


@dataclass
class Dia:
    fecha: date
    del_mes: bool
    hoy: bool
    eventos: list = field(default_factory=list)
    inhabiles: list = field(default_factory=list)

    @property
    def fin_de_semana(self):
        return self.fecha.weekday() >= 5


def leer_mes(texto):
    """Convierte "2026-11" en el primer día del mes. Si no sirve, usa el mes actual."""
    try:
        anio, mes = (int(parte) for parte in texto.split("-"))
        if 1900 <= anio <= 2200:
            return date(anio, mes, 1)
    except (AttributeError, ValueError):
        pass
    return timezone.localdate().replace(day=1)


def correr_mes(primero, cantidad):
    indice = primero.year * 12 + primero.month - 1 + cantidad
    return date(indice // 12, indice % 12 + 1, 1)


def armar(primero, eventos):
    """Devuelve las semanas del mes. `eventos` es un queryset sin filtrar por fecha."""
    hoy = timezone.localdate()
    semanas = calendar.Calendar(firstweekday=0).monthdatescalendar(primero.year, primero.month)
    desde, hasta = semanas[0][0], semanas[-1][-1]
    dias = {
        f: Dia(f, f.month == primero.month, f == hoy) for semana in semanas for f in semana
    }
    for evento in eventos.filter(fecha__range=(desde, hasta)).order_by("fecha", "hora", "pk"):
        evento.vencido = not evento.cumplido and evento.fecha < hoy
        dias[evento.fecha].eventos.append(evento)
    for rango in inhabiles(desde, hasta):
        for f, dia in dias.items():
            if rango.desde <= f <= rango.hasta:
                dia.inhabiles.append(rango)
    return [[dias[f] for f in semana] for semana in semanas]
