"""Conectar el Google Drive del estudio. Solo admins.

La autorización vuelve por la misma dirección que Google Calendar (/google/volver/), que
ya está registrada en Google: ver agenda.views_google.volver.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from agenda.google import cifrado, cliente
from auditoria import registro
from estudios import actual

from . import servicio
from .cliente import ALCANCE
from .models import CarpetaDrive, ConexionDrive

SESION = "drive_oauth"


def _solo_admins(request):
    if settings.LEX_DEMO or not request.user.es_admin:
        raise PermissionDenied


@login_required
def estado(request):
    _solo_admins(request)
    con = ConexionDrive.objects.first()
    return render(request, "drive/estado.html", {
        "con": con if con and con.conectada else None,
        "configurado": bool(settings.LEX_GOOGLE_CLIENT_ID),
        "en_drive": settings.LEX_ARCHIVOS_EN_DRIVE,
        "ejemplo": bool(con and con.conectada) and _puede_sumar_ejemplo(),
    })


@require_POST
@login_required
def conectar(request):
    _solo_admins(request)
    if not settings.LEX_GOOGLE_CLIENT_ID:
        messages.error(request, "Falta configurar el cliente de Google en el servidor.")
        return redirect("drive")
    redireccion = request.build_absolute_uri(reverse("google_volver"))
    url, estado_oauth, verificador = cliente.nuevo_pedido_de_permiso(redireccion, ALCANCE)
    # El estudio va con el pedido: si entretanto cambia de estudio, no se guarda en otro.
    request.session[SESION] = [estado_oauth, verificador, redireccion, actual.actual_id()]
    return redirect(url)


def es_respuesta_de_drive(request):
    guardado = request.session.get(SESION)
    return bool(guardado) and request.GET.get("state") == guardado[0]


def volver(request):
    """Llamada desde /google/volver/ cuando la autorización era para Drive."""
    _solo_admins(request)
    guardado = request.session.pop(SESION)
    if len(guardado) < 4 or guardado[3] != actual.actual_id():
        messages.error(request, "Cambiaste de estudio mientras autorizabas. Empezá de nuevo.")
        return redirect("drive")
    if "code" not in request.GET:
        messages.error(request, "No se autorizó el acceso a Google Drive.")
        return redirect("drive")
    try:
        token = cliente.canjear_codigo(request.GET["code"], guardado[1], guardado[2], alcance=ALCANCE)
    except cliente.ErrorGoogle as error:
        messages.error(request, str(error))
        return redirect("drive")
    con, _ = ConexionDrive.objects.get_or_create()
    cuenta_anterior = con.cuenta
    con.token_cifrado = cifrado.cifrar(token)
    con.conectada_por = request.user
    con.ultimo_error = ""
    con.save()
    servicio.revisar_cuota(con)
    if cuenta_anterior and con.cuenta != cuenta_anterior:
        # Otra cuenta: las carpetas de la anterior no son visibles desde esta.
        con.carpeta_raiz = con.carpeta_causas = con.carpeta_clientes = ""
        con.save(update_fields=["carpeta_raiz", "carpeta_causas", "carpeta_clientes"])
        CarpetaDrive.objects.all().delete()
    registro.anotar("cambio", "drive.conexiondrive", f"Conectó el Drive del estudio ({con.cuenta})", objeto_id=con.pk)
    messages.success(request, f"Drive conectado ({con.cuenta}). Los archivos nuevos se guardan ahí.")
    return redirect("drive")


def _puede_sumar_ejemplo():
    from expedientes.models import Documento, Expediente

    return (
        Expediente.objects.filter(numero__regex=r"^DEMO-[0-9]+$").exists()
        and not Documento.objects.exists()
    )


@require_POST
@login_required
def ejemplo(request):
    """Suma los archivos de ejemplo a las causas de ejemplo, ya con el Drive conectado."""
    from expedientes import datos_inventados

    _solo_admins(request)
    if servicio.conexion() is None or not _puede_sumar_ejemplo():
        messages.error(request, "Primero conectá el Drive; solo se suman a las causas de ejemplo sin archivos.")
        return redirect("drive")
    try:
        with transaction.atomic():
            cantidad = datos_inventados.cargar_archivos(request.user)
    except servicio.ErrorDrive as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, f"Listo: {cantidad} archivos de ejemplo en el Drive del estudio.")
    return redirect("drive")


@require_POST
@login_required
def revisar(request):
    _solo_admins(request)
    con = servicio.conexion()
    if con:
        servicio.revisar_cuota(con)
    return redirect("drive")


@require_POST
@login_required
def desconectar(request):
    _solo_admins(request)
    con = ConexionDrive.objects.first()
    if con:
        con.token_cifrado = ""
        con.save(update_fields=["token_cifrado"])
        registro.anotar("cambio", "drive.conexiondrive", f"Desconectó el Drive del estudio ({con.cuenta})", objeto_id=con.pk)
    messages.success(request, "Drive desconectado. Los archivos siguen en ese Drive, pero Foja ya no los abre.")
    return redirect("drive")
