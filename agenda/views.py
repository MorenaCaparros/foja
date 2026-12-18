from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from caducidad import calculo
from caducidad.models import Control
from comun.vistas import confirmar_borrado, formulario, ir_a, requiere, volver_a
from consultas.models import Consulta
from expedientes.busqueda import buscar
from expedientes.models import Expediente
from instalacion import servicio as instalacion
from usuarios.models import Usuario

from . import avisos, calendario
from .google import sync
from .forms import EventoForm
from .models import Evento

MAXIMO_EN_INICIO = 50
DIAS_EN_LA_TIRA = 14


def _tira(hoy, usuario):
    """Las dos semanas desde el lunes: cada día con un punto por evento sin cumplir."""
    lunes = hoy - timedelta(days=hoy.weekday())
    ultimo = lunes + timedelta(days=DIAS_EN_LA_TIRA - 1)
    eventos = Evento.objects.filter(cumplido=False, fecha__range=(lunes, ultimo))
    if usuario:
        eventos = eventos.filter(responsable=usuario)
    por_dia = {}
    for fecha, tipo in eventos.order_by("fecha", "hora").values_list("fecha", "tipo"):
        por_dia.setdefault(fecha, []).append(tipo)
    inhabiles = list(avisos.inhabiles(lunes, ultimo))
    dias = []
    for numero in range(DIAS_EN_LA_TIRA):
        dia = lunes + timedelta(days=numero)
        tipos = por_dia.get(dia, [])
        dias.append({
            "fecha": dia, "tipos": tipos[:4], "mas": max(len(tipos) - 4, 0), "hoy": dia == hoy,
            "inhabil": dia.weekday() >= 5 or any(i.desde <= dia <= i.hasta for i in inhabiles),
        })
    return dias


def destino(request, evento):
    """Vuelve a la pantalla desde donde se hizo el cambio."""
    if evento.expediente_id:
        defecto = reverse("ficha", args=[evento.expediente_id])
    else:
        defecto = reverse("agenda")
    return volver_a(request, defecto)


@requiere()
def inicio(request):
    # "Todo el estudio" por defecto: así ningún vencimiento queda sin que alguien lo vea.
    if request.GET.get("ver") in ("mio", "todos"):
        request.session["ver_inicio"] = request.GET["ver"]
    ver = request.session.get("ver_inicio", "todos")
    usuario = request.user if ver == "mio" else None
    contexto = {
        "ver": ver, "hoy": timezone.localdate(),
        "dias_aviso": settings.LEX_DIAS_AVISO, "dias_dormida": settings.LEX_DIAS_DORMIDA,
    }
    if request.user.has_perm("agenda.view_evento"):
        vencidos, proximos = avisos.pendientes(usuario)
        contexto.update(
            vencidos=vencidos[:MAXIMO_EN_INICIO], total_vencidos=vencidos.count(),
            proximos=proximos, tira=_tira(contexto["hoy"], usuario),
            vencen_hoy=proximos.filter(fecha=contexto["hoy"], tipo=Evento.Tipo.VENCIMIENTO).count(),
        )
    if request.user.has_perm("agenda.view_evento") and not settings.LEX_DEMO:
        contexto.update(
            revisar=sync.pendientes_de_revision(request.user), google=sync.conexion_de(request.user),
        )
    if request.user.has_perms(["caducidad.view_control", "expedientes.view_expediente"]):
        controles = Control.objects.filter(cerrado=False)
        if usuario:
            controles = controles.filter(expediente__responsable=usuario)
        contexto["caducidades"] = [c for c in calculo.evaluar(controles) if c.resultado.urgente]
    if request.user.has_perm("consultas.view_consulta"):
        llamar = Consulta.objects.filter(
            estado__in=Consulta.ABIERTOS, proximo_contacto__lte=timezone.localdate(),
        ).select_related("persona").order_by("proximo_contacto")
        if usuario:
            llamar = llamar.filter(responsable=usuario)
        contexto["a_contactar"] = llamar
    if request.user.has_perms(["expedientes.view_expediente", "expedientes.view_movimiento"]):
        en_tramite = Expediente.objects.filter(estado=Expediente.Estado.TRAMITE)
        if usuario:
            en_tramite = en_tramite.filter(responsable=usuario)
        contexto["en_tramite"] = en_tramite.count()
        contexto["vacio"] = not Expediente.objects.exists()
        dormidas = avisos.dormidas(usuario)
        contexto.update(dormidas=dormidas[:MAXIMO_EN_INICIO], total_dormidas=dormidas.count())
    if settings.LEX_INSTALADO and request.user.is_superuser:
        contexto["problema_backup"] = instalacion.problema_de_backup()
    return render(request, "agenda/inicio.html", contexto)


@requiere("agenda.view_evento")
def mes(request):
    primero = calendario.leer_mes(request.GET.get("mes"))
    quien = request.GET.get("quien", "")
    tipo = request.GET.get("tipo", "")
    eventos = Evento.objects.select_related("expediente", "responsable")
    personas = Usuario.miembros.filter(is_active=True).order_by("first_name", "username")
    if quien == "mio":
        eventos = eventos.filter(responsable=request.user)
    elif quien.isdigit() and personas.filter(pk=quien).exists():
        eventos = eventos.filter(responsable_id=quien)  # solo gente del propio estudio
    else:
        quien = "" if quien != "mio" else quien
    if tipo in Evento.Tipo.values:
        eventos = eventos.filter(tipo=tipo)
    return render(request, "agenda/mes.html", {
        "semanas": calendario.armar(primero, eventos),
        "titulo_mes": f"{calendario.MESES[primero.month - 1].capitalize()} {primero.year}",
        "mes": f"{primero:%Y-%m}",
        "anterior": f"{calendario.correr_mes(primero, -1):%Y-%m}",
        "siguiente": f"{calendario.correr_mes(primero, 1):%Y-%m}",
        "quien": quien, "tipo": tipo, "tipos": Evento.Tipo.choices,
        "personas": personas,
    })


@requiere("agenda.view_evento", "expedientes.view_expediente")
def elegir_causa(request):
    q = request.GET.get("buscar", "").strip()
    return render(request, "agenda/_elegir_causa.html", {
        "causas": buscar(q)[:8] if q else [], "q": q,
    })


def _sugerido(request):
    """Datos que otra pantalla propone para el alta, como la calculadora de plazos."""
    inicial = {
        campo: request.GET[campo][:largo]
        for campo, largo in (("titulo", 200), ("notas", 2000)) if request.GET.get(campo)
    }
    try:
        inicial["fecha"] = date.fromisoformat(request.GET["fecha"])
    except (KeyError, ValueError):
        pass
    return inicial


def _alta(request, inicial, titulo):
    form = EventoForm(
        request.POST or None,
        initial={
            "tipo": Evento.Tipo.VENCIMIENTO, "fecha": timezone.localdate(),
            "responsable": request.user, **inicial,
        },
    )
    return formulario(
        request, form, titulo=titulo, exito="Agendado.",
        volver=lambda evento: destino(request, evento),
    )


@requiere("agenda.add_evento")
def nuevo(request):
    return _alta(request, _sugerido(request), "Agendar")


@requiere("agenda.add_evento", "expedientes.view_expediente")
def evento_nuevo(request, pk):
    """Alta desde la ficha de una causa, que ya viene elegida."""
    expediente = get_object_or_404(Expediente, pk=pk)
    return _alta(
        request, {**_sugerido(request), "expediente": expediente.pk}, "Agendar en esta causa",
    )


@requiere("agenda.change_evento")
def evento_editar(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    borrar = ""
    if request.user.has_perm("agenda.delete_evento"):
        borrar = reverse("evento_borrar", args=[pk])
    form = EventoForm(request.POST or None, instance=evento, enlace_borrar=borrar)
    return formulario(
        request, form, titulo="Editar agenda", exito="Cambios guardados.",
        volver=lambda guardado: destino(request, guardado),
    )


@require_POST
@requiere("agenda.change_evento")
def evento_marcar(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    # El valor viene explícito: un doble clic no lo vuelve atrás.
    evento.cumplido = request.POST.get("cumplido") == "1"
    evento.save(update_fields=["cumplido"])
    messages.success(request, "Marcado como cumplido." if evento.cumplido else "Quedó pendiente.")
    return ir_a(request, destino(request, evento))


@requiere("agenda.delete_evento")
def evento_borrar(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    return confirmar_borrado(
        request, evento, titulo="Borrar de la agenda", exito="Borrado de la agenda.",
        volver=destino(request, evento),
    )
