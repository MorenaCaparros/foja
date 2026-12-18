"""Búsqueda y orden de la lista de causas."""

import re

from django.db.models import F, OuterRef, Q, Subquery

from comun.texto import normalizar

from .models import Expediente, Parte

SEPARADOR = re.compile(r"\bc\s*/")


def buscar(texto="", fuero="", estado="", orden="caratula"):
    causas = Expediente.objects.all()
    if fuero:
        causas = causas.filter(fuero=fuero)
    if estado:
        causas = causas.filter(estado=estado)

    texto = normalizar(texto)
    partes_caratula = SEPARADOR.split(texto, maxsplit=1)
    if len(partes_caratula) == 2:
        # "pere c/ gom": algo antes y algo después de "c/" en la carátula.
        antes, despues = (re.escape(p.strip()) for p in partes_caratula)
        causas = causas.filter(caratula_busqueda__regex=rf"{antes}.*c ?/.*{despues}")
    else:
        # Cada palabra puede estar en la causa o en cualquiera de sus partes.
        for palabra in texto.split():
            en_partes = Parte.objects.filter(persona__busqueda__contains=palabra)
            causas = causas.filter(
                Q(busqueda__contains=palabra) | Q(pk__in=en_partes.values("expediente"))
            )

    contraria = Parte.objects.filter(
        expediente=OuterRef("pk"), rol=Parte.Rol.CONTRARIO,
    ).order_by("persona__busqueda")
    causas = causas.annotate(orden_contraparte=Subquery(contraria.values("persona__busqueda")[:1]))
    if orden == "contraparte":
        return causas.order_by(F("orden_contraparte").asc(nulls_last=True), "caratula_busqueda", "pk")
    return causas.order_by("caratula_busqueda", "pk")
