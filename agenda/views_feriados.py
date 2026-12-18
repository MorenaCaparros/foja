from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.formularios import CampoFecha, ListaConSugerencias
from comun.vistas import confirmar_borrado, formulario, requiere

from . import feriados
from .models import DiaInhabil


class DiaInhabilForm(forms.ModelForm):
    class Meta:
        model = DiaInhabil
        fields = [
            "tipo", "desde", "hasta", "motivo", "jurisdiccion", "departamento_judicial",
            "a_confirmar",
        ]
        widgets = {"desde": CampoFecha, "hasta": CampoFecha, "jurisdiccion": ListaConSugerencias}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        usadas = DiaInhabil.objects.exclude(jurisdiccion="").values_list("jurisdiccion", flat=True)
        self.fields["jurisdiccion"].widget.opciones = sorted(
            {feriados.PROVINCIA, "Nación", *usadas}
        )

    def save(self, commit=True):
        # Lo que alguien edita pasa a ser propio: una importación posterior no lo pisa.
        self.instance.origen = ""
        return super().save(commit)


def leer_anio(valor):
    return int(valor) if str(valor).isdigit() and 2000 <= int(valor) <= 2100 else None


@requiere("agenda.view_diainhabil")
def lista(request):
    anio = leer_anio(request.GET.get("anio", "")) or timezone.localdate().year
    dias = DiaInhabil.objects.filter(
        desde__lte=f"{anio}-12-31", hasta__gte=f"{anio}-01-01",
    ).order_by("desde", "pk")
    return render(request, "agenda/feriados.html", {
        "dias": dias, "anio": anio, "anterior": anio - 1, "siguiente": anio + 1,
        "a_confirmar": sum(d.a_confirmar for d in dias),
    })


def _volver(anio):
    return f"{reverse('feriados')}?anio={anio}"


@require_POST
@requiere("agenda.add_diainhabil", "agenda.change_diainhabil", "agenda.delete_diainhabil")
def importar(request):
    anio = leer_anio(request.POST.get("anio", ""))
    if anio is None:
        messages.error(request, "Año inválido.")
        return redirect("feriados")
    try:
        messages.success(request, feriados.importar(anio))
    except feriados.ErrorFeriados as error:
        messages.error(request, str(error))
    return redirect(_volver(anio))


@requiere("agenda.add_diainhabil")
def nuevo(request):
    return formulario(
        request, DiaInhabilForm(request.POST or None), titulo="Nuevo día inhábil",
        exito="Guardado.", volver=lambda dia: _volver(dia.desde.year),
    )


@requiere("agenda.change_diainhabil")
def editar(request, pk):
    dia = get_object_or_404(DiaInhabil, pk=pk)
    return formulario(
        request, DiaInhabilForm(request.POST or None, instance=dia), titulo="Editar día inhábil",
        exito="Cambios guardados.", volver=lambda guardado: _volver(guardado.desde.year),
    )


@require_POST
@requiere("agenda.change_diainhabil")
def confirmar(request, pk=None):
    """Un día, o los elegidos con "Seleccionar todos"."""
    if pk:
        dia = get_object_or_404(DiaInhabil, pk=pk)
        dia.a_confirmar, dia.origen = False, ""
        dia.save(update_fields=["a_confirmar", "origen"])
        messages.success(request, f"Confirmado: {dia.motivo}.")
        return redirect(_volver(dia.desde.year))
    ids = [i for i in request.POST.getlist("ids") if i.isdigit()]
    dias = DiaInhabil.objects.filter(pk__in=ids, a_confirmar=True)
    anio = leer_anio(request.POST.get("anio"))
    cantidad = dias.update(a_confirmar=False, origen="")
    if cantidad:
        messages.success(request, f"{cantidad} confirmado{'s' if cantidad != 1 else ''}.")
    else:
        messages.info(request, "No elegiste ninguno para confirmar.")
    return redirect(_volver(anio))


@requiere("agenda.delete_diainhabil")
def borrar(request, pk):
    dia = get_object_or_404(DiaInhabil, pk=pk)
    return confirmar_borrado(
        request, dia, titulo="Borrar día inhábil", exito="Borrado.", volver=_volver(dia.desde.year),
    )
