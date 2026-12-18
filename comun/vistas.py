"""Piezas que comparten todas las pantallas."""

from functools import wraps
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers


def es_htmx(request):
    return request.headers.get("HX-Request") == "true"


def volver_a(request, defecto):
    """La pantalla de origen, si es de este sistema; si no, `defecto`."""
    url = request.POST.get("volver") or request.headers.get("HX-Current-URL")
    if url and url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return url
    return defecto


def requiere(*permisos):
    """Exige sesión y permisos. No deja páginas con datos en la caché del navegador."""

    def decorar(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            if not request.user.is_authenticated:
                if not es_htmx(request):
                    return redirect_to_login(request.get_full_path())
                # Con HTMX hay que mandar la página entera al ingreso, no solo el recuadro.
                actual = urlsplit(request.headers.get("HX-Current-URL", "/"))
                destino = redirect_to_login(actual.path or "/").url
                return HttpResponse(status=204, headers={"HX-Redirect": destino})
            if not request.user.has_perms(permisos):
                raise PermissionDenied
            return vista(request, *args, **kwargs)

        return never_cache(vary_on_headers("HX-Request")(envuelta))

    return decorar


def ir_a(request, destino):
    if es_htmx(request):
        return HttpResponse(status=204, headers={"HX-Redirect": destino})
    return redirect(destino)


def formulario(request, form, *, titulo, volver, exito, guardar=None, boton="Guardar"):
    """Alta o edición. Se ve en un recuadro (HTMX) o como página completa.

    `volver` puede ser una URL o una función que recibe lo guardado.
    """
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                objeto = guardar(form) if guardar else form.save()
        except ValidationError as error:
            # Lo que falla al guardar (por ejemplo, el Drive lleno) se muestra en el formulario.
            form.add_error(None, error)
        else:
            messages.success(request, exito)
            return ir_a(request, volver(objeto) if callable(volver) else volver)
    plantilla = "_formulario.html" if es_htmx(request) else "formulario.html"
    return render(request, plantilla, {
        "form": form, "titulo": titulo, "boton": boton,
        "volver": None if callable(volver) else volver,
    })


def confirmar_borrado(request, objeto, *, titulo, volver, exito):
    if request.method == "POST":
        objeto.delete()
        messages.success(request, exito)
        return ir_a(request, volver)
    plantilla = "_confirmar.html" if es_htmx(request) else "confirmar.html"
    return render(request, plantilla, {"objeto": objeto, "titulo": titulo, "volver": volver})
