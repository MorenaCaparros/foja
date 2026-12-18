"""Todo lo que entró, de todas las causas: quién pagó, cuándo, de qué causa y por qué."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.utils.http import urlencode

from comun.texto import normalizar
from comun.vistas import requiere

from .models import Gasto, Pago

HONORARIOS, PARA_GASTOS = "honorarios", "gastos"


@dataclass
class Cobro:
    fecha: date
    persona: object
    expediente: object
    concepto: str
    clase: str
    pesos: Decimal
    comprobante_id: int | None
    url: str


def _fecha(texto):
    try:
        return parse_date(texto or "")
    except ValueError:  # bien escrita pero imposible, como 31/02
        return None


def reunir(desde=None, hasta=None, buscar=""):
    rango = {}
    if desde:
        rango["fecha__gte"] = desde
    if hasta:
        rango["fecha__lte"] = hasta
    cobros = []
    for p in Pago.objects.filter(**rango).select_related(
        "honorario__persona", "honorario__expediente",
    ):
        h = p.honorario
        cobros.append(Cobro(
            p.fecha, h.persona, h.expediente, " · ".join(filter(None, [h.concepto, p.notas])),
            HONORARIOS, p.pesos, p.comprobante_id, reverse("honorario", args=[h.pk]),
        ))
    # Solo lo que entró: los gastos pagados por el estudio no son cobros.
    for g in Gasto.objects.filter(tipo=Gasto.Tipo.RECIBIDO, **rango).select_related(
        "persona", "expediente",
    ):
        cobros.append(Cobro(
            g.fecha, g.persona, g.expediente, g.concepto, PARA_GASTOS, g.pesos, g.comprobante_id,
            reverse("ficha", args=[g.expediente_id]) + "#gastos",
        ))
    palabras = normalizar(buscar).split()
    if palabras:
        def texto(c):
            causa = c.expediente.caratula if c.expediente else ""
            return normalizar(f"{c.persona or ''} {causa} {c.concepto}")

        cobros = [c for c in cobros if all(palabra in texto(c) for palabra in palabras)]
    return sorted(cobros, key=lambda c: c.fecha, reverse=True)


@requiere("honorarios.view_honorario", "honorarios.view_pago", "honorarios.view_gasto")
def lista(request):
    filtros = {k: request.GET.get(k, "").strip() for k in ("q", "desde", "hasta")}
    cobros = reunir(_fecha(filtros["desde"]), _fecha(filtros["hasta"]), filtros["q"])
    totales = {
        clase: sum((c.pesos for c in cobros if c.clase == clase), Decimal(0))
        for clase in (HONORARIOS, PARA_GASTOS)
    }
    pagina = Paginator(cobros, 30).get_page(request.GET.get("pagina"))
    return render(request, "honorarios/cobros.html", {
        "cobros": pagina.object_list, "pagina": pagina, "filtros": filtros, "totales": totales,
        "parametros": urlencode({k: v for k, v in filtros.items() if v}),
    })
