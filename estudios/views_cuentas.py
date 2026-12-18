"""Registrarse con un estudio nuevo y aceptar invitaciones. Pantallas sin estudio activo."""

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.core import signing
from django.core.cache import cache
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from usuarios import frenos
from usuarios.models import Usuario

from . import actual, correo, miembros
from .forms import CuentaNuevaForm, RegistroForm
from .middleware import CLAVE_SESION
from .models import Estudio, Invitacion, Membresia

SAL_REGISTRO = "foja.registro"
DIAS_PARA_CONFIRMAR = 3
REGISTROS_POR_HORA = 5  # desde un mismo equipo
BACKEND = "usuarios.backends.RolBackend"


def _limpiar_sin_confirmar():
    """Cuentas que nunca confirmaron el correo: liberan el nombre y el correo."""
    Usuario.objects.filter(
        is_active=False, last_login=None, membresias=None, is_superuser=False,
        date_joined__lt=timezone.now() - timedelta(days=DIAS_PARA_CONFIRMAR),
    ).delete()


@never_cache
@sensitive_post_parameters()
def registro(request):
    if not settings.LEX_REGISTRO_ABIERTO or settings.LEX_DEMO:
        raise Http404
    if request.user.is_authenticated:
        return redirect("nuevo_estudio")  # ya tiene cuenta: suma un estudio
    _limpiar_sin_confirmar()
    form = RegistroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["sitio"]:
            return render(request, "estudios/registro_enviado.html")  # programa: no se crea nada
        clave_freno = f"registro:{frenos._equipo(request)}"
        if cache.get(clave_freno, 0) >= REGISTROS_POR_HORA:
            messages.error(request, "Hubo muchos registros desde este equipo. Probá en una hora.")
            return render(request, "estudios/registro.html", {"form": form})
        cache.set(clave_freno, cache.get(clave_freno, 0) + 1, 3600)
        email = form.cleaned_data["email"]
        if Usuario.objects.filter(email__iexact=email).exists():
            # No se dice en pantalla si el correo ya tiene cuenta: se le avisa a ese correo.
            correo.enviar([email], "ya tenés una cuenta",
                          "Alguien intentó registrarse con este correo, pero ya tiene una cuenta "
                          f"en Foja. Para ingresar: {request.build_absolute_uri(reverse('login'))}")
            return render(request, "estudios/registro_enviado.html", {"email": email})
        with transaction.atomic():
            usuario = form.save(commit=False)
            usuario.email, usuario.is_active = email, False
            usuario.save()
        codigo = signing.dumps(
            {"u": usuario.pk, "e": form.cleaned_data["estudio"], "t": form.cleaned_data["tipo"]},
            salt=SAL_REGISTRO,
        )
        enlace = request.build_absolute_uri(reverse("confirmar_registro", args=[codigo]))
        try:
            correo.enviar([email], "confirmá tu correo",
                          f"Hola, {correo.nombre(usuario)}.\n\nPara terminar de crear tu cuenta y "
                          f"el estudio «{form.cleaned_data['estudio']}», abrí este enlace "
                          f"(vale {DIAS_PARA_CONFIRMAR} días):\n\n{enlace}", avisar_error=True)
        except Exception:
            usuario.delete()
            messages.error(request, "No pudimos mandar el correo. Probá de nuevo en un rato.")
            return render(request, "estudios/registro.html", {"form": form})
        return render(request, "estudios/registro_enviado.html", {"email": email})
    return render(request, "estudios/registro.html", {"form": form})


@never_cache
def confirmar_registro(request, codigo):
    try:
        datos = signing.loads(codigo, salt=SAL_REGISTRO, max_age=timedelta(days=DIAS_PARA_CONFIRMAR))
    except signing.BadSignature:
        return render(request, "estudios/enlace_vencido.html", status=400)
    usuario = Usuario.objects.filter(pk=datos["u"]).first()
    if usuario is None or usuario.is_active or usuario.membresias.exists():
        messages.info(request, "Esa cuenta ya estaba confirmada. Ingresá con tu usuario y clave.")
        return redirect("login")
    tipo = datos["t"] if datos["t"] in Estudio.Tipo.values else Estudio.Tipo.INDIVIDUAL
    with transaction.atomic():
        usuario.is_active = usuario.correo_confirmado = True
        usuario.save(update_fields=["is_active", "correo_confirmado"])
        estudio = Estudio.objects.create(nombre=datos["e"][:150], tipo=tipo)
        Membresia.objects.create(estudio=estudio, usuario=usuario, rol=Usuario.Rol.ADMIN)
    login(request, usuario, backend=BACKEND)
    request.session[CLAVE_SESION] = estudio.pk
    messages.success(request, f"¡Listo! Ya podés usar «{estudio.nombre}».")
    return redirect("inicio")


def _invitacion(codigo):
    with actual.ninguno():
        invitacion = Invitacion.todos.select_related("estudio").filter(codigo=codigo).first()
    if invitacion is None:
        raise Http404
    return invitacion


@never_cache
@sensitive_post_parameters()
def invitacion(request, codigo):
    """Aceptar una invitación: con la cuenta abierta, o creando una cuenta nueva."""
    inv = _invitacion(codigo)
    if not inv.vigente:
        return render(request, "estudios/enlace_vencido.html", {"invitacion": True}, status=410)
    contexto = {"inv": inv, "rol": Usuario.Rol(inv.rol).label}
    if request.user.is_authenticated:
        if request.user.email.lower() != inv.email.lower():
            # Si el enlace se reenvía o se filtra, otra cuenta no entra al estudio.
            return render(request, "estudios/invitacion.html", {**contexto, "otro_correo": True})
        if request.method == "POST":
            return _aceptar(request, inv, request.user)
        return render(request, "estudios/invitacion.html", contexto)
    form = CuentaNuevaForm(request.POST or None)
    hay_cuenta = Usuario.objects.filter(email__iexact=inv.email).exists()
    if request.method == "POST" and not hay_cuenta and form.is_valid():
        with transaction.atomic():
            usuario = form.save(commit=False)
            usuario.email = inv.email  # el enlace llegó a ese correo
            usuario.save()
        login(request, usuario, backend=BACKEND)
        return _aceptar(request, inv, usuario)
    return render(request, "estudios/invitacion.html", {**contexto, "form": form, "hay_cuenta": hay_cuenta})


def _aceptar(request, inv, usuario):
    try:
        miembros.aceptar(inv, usuario)
    except miembros.NoSePuede as error:
        messages.error(request, str(error))
        return redirect("inicio")
    request.session[CLAVE_SESION] = inv.estudio_id
    messages.success(request, f"Te sumaste a «{inv.estudio}».")
    return redirect("inicio")
