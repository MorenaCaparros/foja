"""Cuántas consultas terminan en causa, por dónde llegan y cuánto se cobró de ellas."""

from collections import Counter
from decimal import Decimal

from django.db.models import Sum

from comun.texto import normalizar
from honorarios.models import Pago

from .models import Consulta

SIN_ANOTAR = "Sin anotar"


class Grupo:
    def __init__(self, nombre):
        self.nombre = nombre
        self.estados = Counter()
        self.cobrado = Decimal(0)

    def sumar(self, consulta, cobrado):
        self.estados[consulta.estado] += 1
        self.cobrado += cobrado

    @property
    def total(self):
        return sum(self.estados.values())

    @property
    def convertidas(self):
        return self.estados[Consulta.Estado.CONVERTIDA]

    @property
    def descartadas(self):
        return self.estados[Consulta.Estado.DESCARTADA]

    @property
    def abiertas(self):
        return sum(self.estados[estado] for estado in Consulta.ABIERTOS)

    @property
    def porcentaje(self):
        """De las que ya se definieron, cuántas pasaron a causa. None si no hay ninguna."""
        definidas = self.convertidas + self.descartadas
        return round(self.convertidas * 100 / definidas) if definidas else None


def calcular(consultas, con_cobros):
    """Devuelve (totales, grupos por «cómo llegó», de mayor a menor).

    Lo cobrado son los pagos, hasta hoy, de las causas que nacieron de esas consultas.
    """
    consultas = list(consultas)
    cobros = {}
    if con_cobros:
        cobros = {
            fila["honorario__expediente"]: fila["total"]
            for fila in Pago.objects.filter(
                honorario__expediente__in=[c.expediente_id for c in consultas if c.expediente_id],
            ).values("honorario__expediente").annotate(total=Sum("pesos")).order_by()
        }
    totales, grupos = Grupo("Total"), {}
    for consulta in consultas:
        origen = " ".join(consulta.origen.split())
        clave = normalizar(origen)
        grupo = grupos.get(clave)
        if grupo is None:
            grupo = grupos[clave] = Grupo(origen or SIN_ANOTAR)
        # pop: si dos consultas apuntaran a la misma causa, lo cobrado se cuenta una vez.
        cobrado = cobros.pop(consulta.expediente_id, Decimal(0))
        grupo.sumar(consulta, cobrado)
        totales.sumar(consulta, cobrado)
    return totales, sorted(grupos.values(), key=lambda g: (-g.total, normalizar(g.nombre)))
