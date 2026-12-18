"""Ingresar con Google: con una cuenta que ya existe o creando una nueva."""

import re
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from agenda.google.cliente import ErrorGoogle
from auditoria import registro
from usuarios import google_ingreso
from usuarios.models import Usuario
from usuarios.views import pedir_codigo

from . import actual
from .forms import CuentaGoogleForm
from .middleware import CLAVE_SESION
from .models import Estudio, Membresia

PEDIDO = "google_ingreso"
NUEVA = "google_cuenta_nueva"
MINUTOS_PARA_COMPLETAR = 15
BACKEND = "usuarios.backends.RolBackend"


def _exigir():
    if not google_ingreso.disponible():
        raise Http404


def _destino(request, valor):
    seguro = url_has_allowed_host_and_scheme(
        valor, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    )
    return valor if valor and seguro else reverse(settings.LOGIN_REDIRECT_URL)


def _es_invitacion(destino):
    return destino.startswith("/invitacion/")


def _sin_confirmar(usuario):
    """Un registro que nunca confirmó el correo: no es de nadie todavía."""
    return not usuario.is_active and usuario.last_login is None and not usuario.membresias.exists()


@require_POST
def empezar(request):
    """Manda a Google. Con la sesión abierta, sirve para vincular la cuenta de Google."""
    _exigir()
    url, guardar = google_ingreso.nuevo_pedido(request.build_absolute_uri(reverse("google_ingreso_volver")))
    request.session[PEDIDO] = {
        **guardar, "destino": _destino(request, request.POST.get("next", "")),
        "vincular": request.user.is_authenticated,
    }
    return redirect(url)


@never_cache
def volver(request):
    _exigir()
    guardado = request.session.pop(PEDIDO, None)
    if not guardado or request.GET.get("state") != guardado["estado"]:
        messages.error(request, "El pedido a Google no coincide. Empezá de nuevo.")
        return redirect("cuenta" if request.user.is_authenticated else "login")
    if "code" not in request.GET:
        messages.info(request, "No se completó el ingreso con Google.")
        return redirect("cuenta" if guardado["vincular"] else "login")
    try:
        datos = google_ingreso.identidad(request.GET["code"], guardado)
    except ErrorGoogle as error:
        messages.error(request, str(error))
        return redirect("cuenta" if guardado["vincular"] else "login")
    if guardado["vincular"] and request.user.is_authenticated:
        return _vincular(request, datos)
    return _ingresar(request, datos, guardado["destino"])


def _vincular(request, datos):
    otra = Usuario.objects.filter(google_sub=datos["sub"]).exclude(pk=request.user.pk).exists()
    if otra:
        messages.error(request, "Esa cuenta de Google ya está vinculada a otro usuario de Foja.")
    else:
        request.user.google_sub = datos["sub"]
        request.user.save(update_fields=["google_sub"])
        update_session_auth_hash(request, request.user)  # las otras sesiones se cierran
        _anotar(request.user, f"Vinculó la cuenta de Google {datos['email']}")
        messages.success(request, f"Listo: ya podés ingresar con Google ({datos['email']}).")
    return redirect("cuenta")


def _ingresar(request, datos, destino):
    usuario = Usuario.objects.filter(google_sub=datos["sub"]).first()
    if usuario is None:
        # Primera vez con Google: se une a la cuenta con ese correo, que Google confirmó.
        # Solo cuentas cuyo correo ya se probó: una cuenta creada con el correo de otra
        # persona (por ejemplo, desde una invitación) no se le entrega al dueño del correo.
        mismas = [u for u in Usuario.objects.filter(email__iexact=datos["email"], correo_confirmado=True)
                  if not _sin_confirmar(u)]
        if len(mismas) > 1:
            messages.error(request, "Hay más de una cuenta con ese correo. Ingresá con tu usuario y clave.")
            return redirect("login")
        if mismas:
            usuario = mismas[0]
            if usuario.is_active:
                Usuario.objects.filter(pk=usuario.pk).update(google_sub=datos["sub"])
                usuario.google_sub = datos["sub"]
                _anotar(usuario, f"Vinculó la cuenta de Google {datos['email']} al ingresar")
    if usuario is None:
        if not (settings.LEX_REGISTRO_ABIERTO or _es_invitacion(destino)):
            messages.error(request, "No hay ninguna cuenta con ese correo de Google.")
            return redirect("login")
        request.session[NUEVA] = {**datos, "destino": destino, "vence": time.time() + MINUTOS_PARA_COMPLETAR * 60}
        return redirect("google_cuenta_nueva")
    if not usuario.is_active:
        messages.error(request, "Esa cuenta está desactivada.")
        return redirect("login")
    if usuario.segundo_activo:
        return pedir_codigo(request, usuario, destino)
    login(request, usuario, backend=BACKEND)
    return redirect(destino)


def _nombre_de_usuario(email):
    base = re.sub(r"[^\w.+-]", "", email.split("@")[0])[:30] or "usuario"
    nombre, numero = base, 1
    while Usuario.objects.filter(username__iexact=nombre).exists():
        numero += 1
        nombre = f"{base}{numero}"
    return nombre


@never_cache
def cuenta_nueva(request):
    """Completar la cuenta que viene de Google: el estudio y aceptar los términos."""
    _exigir()
    datos = request.session.get(NUEVA)
    if not datos or datos["vence"] < time.time():
        request.session.pop(NUEVA, None)
        messages.error(request, "Pasó mucho tiempo. Ingresá con Google de nuevo.")
        return redirect("login")
    con_estudio = not _es_invitacion(datos["destino"])
    form = CuentaGoogleForm(request.POST or None, con_estudio=con_estudio)
    if request.method == "POST" and form.is_valid():
        try:
            usuario, estudio = _crear(datos, form.cleaned_data if con_estudio else None)
        except IntegrityError:
            messages.error(request, "Esa cuenta de Google ya tiene usuario. Ingresá de nuevo.")
            return redirect("login")
        del request.session[NUEVA]
        login(request, usuario, backend=BACKEND)
        if estudio is None:
            return redirect(datos["destino"])
        request.session[CLAVE_SESION] = estudio.pk
        messages.success(request, f"¡Listo! Ya podés usar «{estudio.nombre}».")
        return redirect("inicio")
    return render(request, "estudios/cuenta_google.html", {
        "form": form, "datos": datos, "con_estudio": con_estudio,
    })


def _crear(datos, estudio_datos):
    # Fuera de cualquier estudio abierto: la cuenta nueva no se suma sola a ninguno.
    with actual.ninguno(), transaction.atomic():
        # Si alguien había empezado un registro con este correo sin confirmarlo, se descarta:
        # Google acaba de confirmar quién es el dueño.
        for previo in Usuario.objects.filter(email__iexact=datos["email"]):
            if _sin_confirmar(previo):
                previo.delete()
            elif previo.correo_confirmado:
                raise IntegrityError("ya hay una cuenta con ese correo")
            # Una cuenta con ese correo sin confirmar queda aparte: no es de esta persona.
        usuario = Usuario(
            username=_nombre_de_usuario(datos["email"]), email=datos["email"],
            first_name=datos["nombre"], last_name=datos["apellido"], google_sub=datos["sub"],
            correo_confirmado=True,
        )
        usuario.set_unusable_password()
        usuario.save()
        estudio = None
        if estudio_datos:
            estudio = Estudio.objects.create(nombre=estudio_datos["estudio"], tipo=estudio_datos["tipo"])
            Membresia.objects.create(estudio=estudio, usuario=usuario, rol=Usuario.Rol.ADMIN)
    return usuario, estudio


@require_POST
def desvincular(request):
    _exigir()
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.has_usable_password():
        messages.error(request, "Primero creá una clave: si no, no tendrías cómo ingresar.")
    else:
        request.user.google_sub = None
        request.user.save(update_fields=["google_sub"])
        update_session_auth_hash(request, request.user)
        _anotar(request.user, "Desvinculó su cuenta de Google")
        messages.success(request, "Cuenta de Google desvinculada.")
    return redirect("cuenta")


def _anotar(usuario, que):
    registro.anotar("cambio", "usuarios.usuario", f"{que}: {usuario.username}", objeto_id=usuario.pk)
