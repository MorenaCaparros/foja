from django.contrib import messages
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.vistas import confirmar_borrado, formulario, ir_a, requiere
from expedientes.models import Expediente

from . import calculo
from .forms import ActoForm, ControlForm, ReglaForm, SuspensionForm
from .models import Control, Regla, Suspension


def url_control(pk):
    return reverse("control", args=[pk])


@requiere("caducidad.view_control", "expedientes.view_expediente")
def lista(request):
    ver_todos = request.GET.get("todos") == "1"
    controles = Control.objects.all() if ver_todos else Control.objects.filter(cerrado=False)
    return render(request, "caducidad/lista.html", {
        "controles": calculo.evaluar(controles), "ver_todos": ver_todos,
    })


@requiere("caducidad.view_control", "expedientes.view_expediente")
def detalle(request, pk):
    control = calculo.evaluar(Control.objects.filter(pk=get_object_or_404(Control, pk=pk).pk))[0]
    return render(request, "caducidad/detalle.html", {"control": control})


@requiere("caducidad.add_control", "expedientes.view_expediente")
def nuevo(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    form = ControlForm(
        request.POST or None,
        instance=Control(expediente=expediente, modificado_por=request.user),
    )
    return formulario(
        request, form, titulo="Controlar caducidad", exito="Control creado.",
        volver=lambda control: url_control(control.pk),
    )


@requiere("caducidad.change_control")
def editar(request, pk):
    control = get_object_or_404(Control, pk=pk)
    control.modificado_por = request.user
    return formulario(
        request, ControlForm(request.POST or None, instance=control),
        titulo="Editar control", exito="Cambios guardados.", volver=url_control(pk),
    )


@requiere("caducidad.change_control")
def registrar_acto(request, pk):
    control = get_object_or_404(Control, pk=pk)
    control.modificado_por = request.user
    form = ActoForm(request.POST or None, control=control, initial={"fecha": timezone.localdate()})
    return formulario(
        request, form, titulo="Registrar acto impulsorio", exito="Plazo reiniciado.",
        volver=url_control(pk),
    )


@requiere("caducidad.delete_control")
def borrar(request, pk):
    control = get_object_or_404(Control, pk=pk)
    return confirmar_borrado(
        request, control, titulo="Borrar control de caducidad", exito="Control borrado.",
        volver=reverse("ficha", args=[control.expediente_id]),
    )


@requiere("caducidad.change_control")
def suspension_nueva(request, pk):
    control = get_object_or_404(Control, pk=pk)
    form = SuspensionForm(request.POST or None, instance=Suspension(control=control))
    return formulario(
        request, form, titulo="Cargar suspensión", exito="Suspensión cargada.",
        volver=url_control(pk),
    )


@requiere("caducidad.change_control")
def suspension_editar(request, pk):
    suspension = get_object_or_404(Suspension, pk=pk)
    return formulario(
        request, SuspensionForm(request.POST or None, instance=suspension),
        titulo="Editar suspensión", exito="Cambios guardados.",
        volver=url_control(suspension.control_id),
    )


@requiere("caducidad.change_control")
def suspension_borrar(request, pk):
    suspension = get_object_or_404(Suspension, pk=pk)
    return confirmar_borrado(
        request, suspension, titulo="Borrar suspensión", exito="Suspensión borrada.",
        volver=url_control(suspension.control_id),
    )


@requiere("caducidad.view_regla")
def reglas(request):
    return render(request, "caducidad/reglas.html", {
        "reglas": Regla.objects.select_related("validada_por"),
    })


@requiere("caducidad.add_regla")
def regla_nueva(request):
    return formulario(
        request, ReglaForm(request.POST or None), titulo="Nueva regla",
        exito="Regla creada. Falta validarla.", volver=reverse("reglas"),
    )


@requiere("caducidad.change_regla")
def regla_editar(request, pk):
    regla = get_object_or_404(Regla, pk=pk)
    return formulario(
        request, ReglaForm(request.POST or None, instance=regla), titulo="Editar regla",
        exito="Cambios guardados.", volver=reverse("reglas"),
    )


@require_POST
@requiere("caducidad.change_regla")
def regla_validar(request, pk=None):
    """Una regla, o las elegidas con "Seleccionar todas"."""
    ids = [pk] if pk else request.POST.getlist("ids")
    reglas = Regla.objects.filter(pk__in=[i for i in map(str, ids) if i.isdigit()], validada_el=None)
    if pk:
        get_object_or_404(Regla, pk=pk)
    # Solo quien ejerce la abogacía puede dar por buena una regla.
    if request.user.rol not in ("admin", "abogado"):
        messages.error(request, "La validación la hace un abogado o abogada.")
    elif not reglas.exists():
        messages.info(request, "No elegiste ninguna regla sin validar.")
    else:
        cantidad = reglas.update(validada_por=request.user, validada_el=timezone.localdate())
        messages.success(request, "Regla validada." if cantidad == 1 else f"{cantidad} reglas validadas.")
    return redirect("reglas")


@requiere("caducidad.delete_regla")
def regla_borrar(request, pk):
    regla = get_object_or_404(Regla, pk=pk)
    try:
        return confirmar_borrado(
            request, regla, titulo="Borrar regla", exito="Regla borrada.", volver=reverse("reglas"),
        )
    except ProtectedError:
        messages.error(request, "Hay causas que usan esa regla. Desactivala en lugar de borrarla.")
        return ir_a(request, reverse("reglas"))
