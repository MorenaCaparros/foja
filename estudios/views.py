from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from auditoria import registro
from comun.vistas import requiere
from usuarios.models import Usuario

from . import correo, miembros
from .forms import ConfigEstudioForm, InvitarForm
from .middleware import CLAVE_SESION
from .models import Estudio, Invitacion, Membresia, PedidoDeBaja

# Estudios que una misma cuenta puede crear como admin, para frenar abusos.
MAXIMO_PROPIOS = 3


@require_POST
@requiere()
def elegir(request, pk):
    """Pasar a trabajar con otro estudio de los que la persona es miembro."""
    if pk not in dict(request.estudios):
        raise Http404
    request.session[CLAVE_SESION] = pk
    return redirect("inicio")


class NuevoEstudioForm(forms.ModelForm):
    class Meta:
        model = Estudio
        fields = ["nombre", "tipo"]
        labels = {"nombre": "Nombre del estudio", "tipo": "¿Cómo trabajás?"}
        widgets = {"tipo": forms.RadioSelect}


@requiere()
def nuevo(request):
    """Un estudio aparte, por ejemplo para el trabajo independiente. Queda vacío y separado."""
    propios = Membresia.objects.filter(
        usuario=request.user, activa=True, rol=Usuario.Rol.ADMIN,
    ).count()
    if propios >= MAXIMO_PROPIOS:
        messages.error(request, f"Ya administrás {propios} estudios, que es el máximo.")
        return redirect("inicio")
    form = NuevoEstudioForm(request.POST or None, initial={"tipo": Estudio.Tipo.INDIVIDUAL})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            estudio = form.save()
            Membresia.objects.create(estudio=estudio, usuario=request.user, rol=Usuario.Rol.ADMIN)
            registro.anotar(
                "alta", "estudios.estudio", f"Estudio creado por {request.user.username}",
                objeto_id=estudio.pk, estudio_id=estudio.pk,
            )
        request.session[CLAVE_SESION] = estudio.pk
        messages.success(request, f"Listo. Ahora estás trabajando en «{estudio.nombre}».")
        return redirect("inicio")
    return render(request, "estudios/nuevo.html", {"form": form})


@require_POST
@requiere()
def ejemplo(request):
    """Carga causas, agenda, escritos y demás inventados en un estudio vacío, para probar."""
    from collections import defaultdict

    from django.conf import settings

    from expedientes import datos_inventados
    from expedientes.models import Expediente
    from personas.models import Persona

    if not request.estudio_id or not request.user.es_admin:
        raise Http404
    if Expediente.objects.exists() or Persona.objects.exists():
        messages.error(request, "Los datos de ejemplo solo se cargan en un estudio vacío.")
        return redirect("inicio")
    from drive import servicio as drive

    # Todo queda a cargo de quien los pide. Los archivos van solo donde quedan guardados:
    # el disco de la PC o, en la web, el Drive del estudio si ya está conectado.
    usuarios = defaultdict(lambda: request.user)
    con_archivos = not settings.LEX_DEMO and (not settings.LEX_ARCHIVOS_EN_DRIVE or drive.conexion() is not None)
    try:
        with transaction.atomic():
            datos_inventados.cargar(usuarios, con_archivos=con_archivos)
            registro.anotar("alta", "estudios.estudio", "Cargó los datos de ejemplo", objeto_id=request.estudio_id)
    except drive.ErrorDrive as error:
        messages.error(request, " ".join(error.messages))
        return redirect("inicio")
    extra = "" if con_archivos else " Los archivos de ejemplo se suman desde Administrar → Google Drive, una vez conectado."
    messages.success(request, "Listo: cargamos causas, personas, agenda y escritos inventados para que pruebes." + extra)
    return redirect("inicio")


# --- Personas del estudio ------------------------------------------------------------

def _clave_ok(request):
    """Las acciones delicadas piden la clave otra vez (mismo freno que el ingreso)."""
    from usuarios.views import ClaveForm

    form = ClaveForm(request.POST, request=request)
    if form.is_valid():
        return True
    messages.error(request, " ".join(form.errors.get("clave", ["Falta la clave."])))
    return False


def _persona(request, campo):
    pk = request.POST.get(campo)
    if not pk or not str(pk).isdigit():
        return None
    return miembros.miembro(request.estudio_id, int(pk)).usuario


@requiere()
def personas(request):
    if request.estudio_id is None:
        raise Http404  # soporte sin estudio
    estudio = Estudio.objects.get(pk=request.estudio_id)
    yo_admin = request.user.es_admin
    if request.method == "POST":
        try:
            respuesta = _accion(request, estudio)
        except miembros.NoSePuede as error:
            messages.error(request, str(error))
            respuesta = None
        return respuesta or redirect("personas_estudio")

    lista = list(
        Membresia.objects.filter(estudio=estudio, activa=True)
        .select_related("usuario").order_by("usuario__first_name", "usuario__username")
    )
    for m in lista:
        m.pendientes = miembros.pendientes_de(m)
    pedidos = [p for p in PedidoDeBaja.objects.select_related("persona", "pedido_por") if p.pendiente]
    invitaciones = (
        [i for i in Invitacion.objects.select_related("invitada_por") if i.vigente] if yo_admin else []
    )
    yo = next((m for m in lista if m.usuario_id == request.user.pk), None)
    return render(request, "estudios/personas.html", {
        "estudio": estudio, "lista": lista, "pedidos": pedidos, "invitaciones": invitaciones,
        "yo": yo, "yo_admin": yo_admin, "roles": Usuario.Rol.choices,
        "invitar": InvitarForm(), "config": ConfigEstudioForm(instance=estudio),
        "enlace_nuevo": request.session.pop("enlace_invitacion", ""),
    })


def _accion(request, estudio):
    accion, yo = request.POST.get("accion"), request.user
    if accion == "irse":
        if not _clave_ok(request):
            return None
        membresia = miembros.miembro(estudio.pk, yo.pk)
        miembros.irse(membresia, _persona(request, "reasignar_a"))
        request.session.pop(CLAVE_SESION, None)
        messages.success(request, f"Ya no estás en «{estudio.nombre}».")
        return redirect("inicio")
    if accion == "anular_pedido":
        miembros.anular_baja(_pedido(request), yo)
        messages.success(request, "Pedido anulado.")
        return None
    if not yo.es_admin:
        raise miembros.NoSePuede("Solo quien administra el estudio puede hacerlo.")
    if accion == "invitar":
        form = InvitarForm(request.POST)
        if not form.is_valid():
            raise miembros.NoSePuede("Revisá el correo y el rol de la invitación.")
        inv = miembros.invitar(estudio.pk, form.cleaned_data["email"], form.cleaned_data["rol"], yo)
        enlace = request.build_absolute_uri(reverse("invitacion", args=[inv.codigo]))
        enviado = correo.enviar(
            [inv.email], f"te invitaron a «{estudio.nombre}»",
            f"{correo.nombre(yo)} te invitó a sumarte a «{estudio.nombre}» en Foja como "
            f"{Usuario.Rol(inv.rol).label}.\n\nPara aceptar, abrí este enlace (vale 7 días y "
            f"sirve una sola vez):\n\n{enlace}",
        )
        request.session["enlace_invitacion"] = enlace
        messages.success(request, f"Invitación {'enviada a' if enviado else 'creada para'} {inv.email}.")
        return None
    if accion == "anular_invitacion":
        inv = Invitacion.objects.filter(pk=request.POST.get("invitacion") or 0).first()
        if inv:
            inv.anulada = True
            inv.save(update_fields=["anulada"])
            messages.success(request, "Invitación anulada.")
        return None
    if accion == "confirmar_pedido":
        if not _clave_ok(request):
            return None
        miembros.confirmar_baja(_pedido(request), yo)
        messages.success(request, "Confirmado: esa persona ya no está en el estudio.")
        return None
    if accion == "config":
        antes = estudio.baja_de_admin
        form = ConfigEstudioForm(request.POST, instance=estudio)
        if form.is_valid():
            if (
                antes == Estudio.BajaDeAdmin.SOPORTE and not yo.is_superuser
                and form.cleaned_data["baja_de_admin"] != Estudio.BajaDeAdmin.SOPORTE
            ):
                # Si no, un admin la cambia y saca a otro sin que soporte lo vea.
                raise miembros.NoSePuede(
                    "Que lo decida soporte no se puede deshacer desde acá: pedíselo a soporte."
                )
            form.save()
            messages.success(request, "Guardado.")
        return None
    # Lo que sigue es sobre una persona del estudio, y pide la clave.
    if not _clave_ok(request):
        return None
    membresia = miembros.miembro(estudio.pk, request.POST.get("persona") or 0)
    if accion == "rol":
        miembros.cambiar_rol(membresia, request.POST.get("rol", ""), yo)
        messages.success(request, "Rol cambiado.")
    elif accion == "sacar":
        miembros.sacar(membresia, yo, _persona(request, "reasignar_a"))
        messages.success(request, f"{correo.nombre(membresia.usuario)} ya no está en el estudio.")
    elif accion == "pedir_baja":
        pedido = miembros.pedir_baja_admin(membresia, yo)
        messages.success(request, "Pedido registrado. " + (
            "Lo decide soporte." if pedido.para_soporte
            else "Tiene que confirmarlo otra persona admin."
        ))
    return None


def _pedido(request):
    pedido = PedidoDeBaja.objects.filter(pk=request.POST.get("pedido") or 0).first()
    if pedido is None:
        raise miembros.NoSePuede("Ese pedido no existe.")
    return pedido
