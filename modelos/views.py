from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.formularios import CampoFecha
from comun.vistas import confirmar_borrado, formulario, requiere
from expedientes.models import Escrito, Expediente
from expedientes.texto_enriquecido import delta_valido

from . import relleno
from .models import Modelo


class ModeloForm(forms.ModelForm):
    class Meta:
        model = Modelo
        fields = ["nombre", "categoria", "activo"]


class ModeloGuardarForm(ModeloForm):
    contenido = forms.JSONField()
    html = forms.CharField(required=False, strip=False)
    version = forms.IntegerField(min_value=1)

    def clean_contenido(self):
        contenido = self.cleaned_data["contenido"]
        if not delta_valido(contenido):
            raise forms.ValidationError("El texto tiene un formato que no se puede guardar.")
        return contenido


def por_tipo(modelos):
    """[(nombre del tipo, modelos)] en el orden de la lista de tipos, sin los vacíos."""
    ordenados = list(modelos.order_by("nombre", "pk"))
    grupos = (
        (nombre, [m for m in ordenados if m.categoria == valor])
        for valor, nombre in Modelo.Categoria.choices
    )
    return [(nombre, lista) for nombre, lista in grupos if lista]


class UsarModeloForm(forms.Form):
    modelo = forms.ModelChoiceField(Modelo.objects.filter(activo=True))
    titulo = forms.CharField(
        label="Título", max_length=200, required=False,
        help_text="Si lo dejás vacío se usa el nombre del modelo.",
    )
    fecha = forms.DateField(widget=CampoFecha, initial=timezone.localdate)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["modelo"]
        # La lista desplegable separada por tipo.
        campo.choices = [("", campo.empty_label)] + [
            (tipo, [(m.pk, m.nombre) for m in modelos])
            for tipo, modelos in por_tipo(campo.queryset)
        ]


@requiere("modelos.view_modelo")
def lista(request):
    return render(request, "modelos/lista.html", {"grupos": por_tipo(Modelo.objects.all())})


@requiere("modelos.add_modelo", "modelos.change_modelo")
def nuevo(request):
    form = ModeloForm(request.POST or None, initial={"categoria": Modelo.Categoria.ESCRITO})
    # Al crear no hace falta marcar si está activo.
    del form.fields["activo"]
    return formulario(
        request, form, titulo="Nuevo modelo", boton="Crear y escribir", exito="Modelo creado.",
        volver=lambda m: reverse("modelo_editar", args=[m.pk]),
    )


@requiere("modelos.change_modelo")
def editar(request, pk):
    modelo = get_object_or_404(Modelo, pk=pk)
    return render(request, "modelos/editar.html", {
        "modelo": modelo, "form": ModeloForm(instance=modelo), "variables": relleno.VARIABLES,
    })


@require_POST
@requiere("modelos.change_modelo")
def guardar(request, pk):
    with transaction.atomic():
        modelo = get_object_or_404(Modelo.objects.select_for_update(), pk=pk)
        version_actual = modelo.version
        form = ModeloGuardarForm(request.POST, instance=modelo)
        if not form.is_valid():
            errores = " ".join(e for lista in form.errors.values() for e in lista)
            return JsonResponse({"error": f"Revisá {', '.join(form.errors)}: {errores}"}, status=400)
        if form.cleaned_data["version"] != version_actual:
            return JsonResponse(
                {"error": "Otra persona (u otra ventana) modificó este modelo."}, status=409,
            )
        modelo.contenido = form.cleaned_data["contenido"]
        modelo.html = form.cleaned_data["html"]
        modelo.version = version_actual + 1
        form.save()
    return JsonResponse({"version": modelo.version})


@requiere("modelos.delete_modelo")
def borrar(request, pk):
    modelo = get_object_or_404(Modelo, pk=pk)
    return confirmar_borrado(
        request, modelo, titulo="Borrar modelo", exito="Modelo borrado.", volver=reverse("modelos"),
    )


@requiere("modelos.view_modelo", "expedientes.add_escrito", "expedientes.change_escrito")
def usar(request, pk):
    """Crea en la causa un escrito a partir de un modelo, con sus datos completados."""
    expediente = get_object_or_404(Expediente, pk=pk)
    form = UsarModeloForm(request.POST or None)

    def crear(form):
        modelo = form.cleaned_data["modelo"]
        contenido, faltan, desconocidos = relleno.completar(
            modelo.contenido or {"ops": []}, relleno.datos_de(expediente, request.user),
        )
        if faltan:
            messages.error(request, f"Completá a mano lo marcado: {', '.join(faltan)}.")
        if desconocidos:
            messages.error(
                request, f"El modelo usa datos que no existen: {', '.join(desconocidos)}.",
            )
        return Escrito.objects.create(
            expediente=expediente, titulo=form.cleaned_data["titulo"] or modelo.nombre[:200],
            fecha=form.cleaned_data["fecha"], contenido=contenido,
            html=relleno.a_html(contenido),
            creado_por=request.user, modificado_por=request.user,
        )

    return formulario(
        request, form, titulo="Escrito desde un modelo", boton="Crear", guardar=crear,
        exito="Escrito creado. Revisalo antes de presentarlo.",
        volver=lambda e: reverse("escrito_editar", args=[e.pk]),
    )
