"""Pantallas que solo existen en la PC instalada: primer usuario y backups."""

import tempfile
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from auditoria import registro
from config import instalacion
from respaldos.exportar import exportar
from usuarios.models import Usuario
from usuarios.views import pedir_codigo

from . import certificado, servicio
from .forms import CopiaForm, IngresoForm, PrimerUsuarioForm
from .permisos import en_esta_pc


def _sin_usuarios():
    return settings.LEX_INSTALADO and not Usuario.objects.exists()


class Ingresar(LoginView):
    authentication_form = IngresoForm

    def dispatch(self, request, *args, **kwargs):
        if _sin_usuarios():
            if en_esta_pc(request):
                return redirect("primer_ingreso")
            return render(request, "instalacion/todavia_no.html")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        usuario = form.get_user()
        # En la demo los usuarios se comparten: no hay segundo paso.
        if usuario.segundo_activo and not settings.LEX_DEMO:
            return pedir_codigo(self.request, usuario, self.get_success_url())
        return super().form_valid(form)


def primer_ingreso(request):
    """Crea la cuenta que administra. Solo desde esta PC y solo si no hay ninguna."""
    if not (_sin_usuarios() and en_esta_pc(request)):
        raise Http404
    form = PrimerUsuarioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if Usuario.objects.exists():
                raise Http404
            usuario = form.save(commit=False)
            usuario.is_staff = usuario.is_superuser = True
            usuario.save()
        login(request, usuario, backend="usuarios.backends.RolBackend")
        messages.success(request, "Usuario creado. Antes de empezar, anotá la clave de los backups.")
        return redirect("esta_pc")
    return render(request, "instalacion/primer_ingreso.html", {"form": form})


def _solo_quien_administra(vista):
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        # Muestra la clave de los backups: nunca por la red.
        if not (request.user.is_superuser and en_esta_pc(request)):
            raise PermissionDenied
        return vista(request, *args, **kwargs)

    controlada = login_required(envuelta)

    @wraps(vista)
    def solo_instalado(request, *args, **kwargs):
        if not settings.LEX_INSTALADO:
            raise Http404
        return controlada(request, *args, **kwargs)

    return solo_instalado


@_solo_quien_administra
def esta_pc(request):
    form = CopiaForm(request.POST or None, initial={"carpeta": settings.LEX_BACKUP_COPIA})
    if request.method == "POST" and form.is_valid():
        carpeta = form.cleaned_data["carpeta"]
        instalacion.guardar(settings.LEX_DATOS, "LEX_BACKUP_COPIA", carpeta)
        settings.LEX_BACKUP_COPIA = carpeta  # el servidor en marcha la usa desde ahora
        messages.success(
            request,
            "Guardado. Tocá «Hacer un backup ahora» para probarla." if carpeta
            else "Ya no se hace segunda copia.",
        )
        return redirect("esta_pc")
    nombre, ips = instalacion.direcciones()
    # Lo guardado rige desde el próximo encendido.
    guardado = instalacion.leer(settings.LEX_DATOS).get("LEX_HTTPS") == "1"
    protocolo = "https" if settings.LEX_HTTPS else "http"
    return render(request, "instalacion/esta_pc.html", {
        "form": form,
        "en_red": settings.LEX_RED,
        "direcciones": [f"{protocolo}://{n}:{settings.LEX_PUERTO}/" for n in (nombre, *ips)],
        "https": settings.LEX_HTTPS,
        "https_pedido": guardado,
        "certificado": certificado.revisar(settings.LEX_DATOS, nombre),
        "carpeta_datos": settings.LEX_DATOS,
        "carpeta_backups": settings.LEX_BACKUP_DIR,
        "clave": settings.LEX_BACKUP_CLAVE,
        "ultimo": servicio.ultimo_backup(),
        "problema": servicio.problema_de_backup(),
        "copia": settings.LEX_BACKUP_COPIA,
    })


@_solo_quien_administra
@require_POST
def backup_ahora(request):
    try:
        call_command("backup")
    except Exception as error:
        messages.error(request, f"El backup falló: {error}")
    else:
        messages.success(request, "Backup hecho y verificado.")
    return redirect("esta_pc")


@_solo_quien_administra
@require_POST
def cambiar_https(request):
    orden = request.POST.get("orden")
    if orden not in ("activar", "desactivar", "nuevo"):
        raise Http404
    datos = settings.LEX_DATOS
    try:
        if orden == "nuevo" or (orden == "activar" and not certificado.existe(datos)):
            certificado.crear(datos, instalacion.anfitriones())
    except (OSError, ValueError) as error:
        messages.error(request, f"No se pudo crear el certificado: {error}")
        return redirect("esta_pc")
    if orden != "nuevo":
        instalacion.guardar(datos, "LEX_HTTPS", "1" if orden == "activar" else "0")
    registro.anotar("cambio", "usuarios.usuario", {
        "activar": "Conexión cifrada activada", "desactivar": "Conexión cifrada desactivada",
        "nuevo": "Certificado nuevo para la conexión cifrada",
    }[orden])
    messages.success(
        request, "Guardado. Apagá el sistema y volvé a abrirlo para que tome el cambio.",
    )
    return redirect("esta_pc")


@_solo_quien_administra
def bajar_certificado(request):
    """Es la parte pública: se copia a cada computadora para instalarlo."""
    ruta = certificado.rutas(settings.LEX_DATOS)[0]
    if not ruta.is_file():
        raise Http404
    return FileResponse(
        ruta.open("rb"), as_attachment=True, filename=certificado.AUTORIDAD,
        content_type="application/x-x509-ca-cert",
    )


@_solo_quien_administra
@require_POST
def exportar_todo(request):
    """Baja un ZIP sin cifrar con todo: por eso solo desde esta PC, y queda anotado."""
    temporal = tempfile.TemporaryFile()  # se borra solo al terminar la descarga
    try:
        faltan = exportar(temporal)
    except Exception as error:
        temporal.close()
        messages.error(request, f"No se pudo exportar: {error}")
        return redirect("esta_pc")
    detalle = "todos los datos en un ZIP"
    if faltan:
        detalle += f" (faltaban {len(faltan)} archivos en el disco)"
    registro.anotar("exportacion", "usuarios.usuario", detalle)
    temporal.seek(0)
    return FileResponse(
        temporal, as_attachment=True,
        filename=f"estudio-datos-{timezone.localtime():%Y%m%d-%H%M}.zip",
    )

