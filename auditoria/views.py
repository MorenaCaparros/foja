from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from expedientes.models import Expediente
from usuarios.models import Usuario

from .models import Cambio
from .registro import MODELOS

POR_PAGINA = 50


@never_cache
@login_required
def cambios(request):
    # Muestra de todo, incluidos importes y datos borrados: solo quien administra.
    if not request.user.es_admin:
        raise PermissionDenied
    filtros = {
        clave: request.GET.get(clave, "") for clave in ("usuario", "tipo", "accion", "causa")
    }
    lista = Cambio.objects.all()
    if filtros["usuario"].isdecimal():
        lista = lista.filter(usuario_id=filtros["usuario"])
    if filtros["tipo"] in MODELOS:
        lista = lista.filter(modelo=filtros["tipo"])
    if filtros["accion"] in Cambio.Accion.values:
        lista = lista.filter(accion=filtros["accion"])
    causa = None
    if filtros["causa"].isdecimal():
        lista = lista.filter(expediente_id=filtros["causa"])
        causa = Expediente.objects.filter(pk=filtros["causa"]).first()
    pagina = Paginator(lista, POR_PAGINA).get_page(request.GET.get("pagina"))
    causas = Expediente.objects.in_bulk({c.expediente_id for c in pagina if c.expediente_id})
    for cambio in pagina:
        cambio.tipo = MODELOS.get(cambio.modelo, cambio.modelo)
        cambio.causa = causas.get(cambio.expediente_id)
    return render(request, "auditoria/cambios.html", {
        "pagina": pagina,
        "filtros": filtros,
        "causa": causa,
        "usuarios": Usuario.miembros.order_by("first_name", "username"),
        "tipos": sorted(MODELOS.items(), key=lambda par: par[1]),
        "acciones": Cambio.Accion.choices,
        "parametros": urlencode({k: v for k, v in filtros.items() if v}),
    })
