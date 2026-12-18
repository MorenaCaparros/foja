from django.shortcuts import get_object_or_404, render

from comun.vistas import es_htmx, requiere

from . import busqueda_global
from .models import Expediente


@requiere()
def buscar(request):
    q = request.GET.get("q", "").strip()[:200]
    causa = None
    pk = request.GET.get("causa", "")
    if pk.isdigit() and request.user.has_perm("expedientes.view_expediente"):
        causa = get_object_or_404(Expediente, pk=pk)
    # El recuadro de Ctrl+K muestra pocos resultados por grupo.
    rapido = es_htmx(request)
    grupos = busqueda_global.buscar(q, request.user, causa, limite=5 if rapido else 50)
    plantilla = "buscar/_resultados.html" if rapido else "buscar/pagina.html"
    return render(request, plantilla, {
        "q": q, "causa": causa, "grupos": grupos, "rapido": rapido,
        "muy_corto": 0 < len(q) < busqueda_global.MINIMO,
    })
