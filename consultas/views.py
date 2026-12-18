from django import forms
from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.formularios import CampoFecha, ListaConSugerencias
from comun.vistas import confirmar_borrado, formulario, requiere
from expedientes.forms import ExpedienteForm
from expedientes.models import Parte
from personas.models import Persona, solo_digitos
from usuarios.models import Usuario

from . import conflictos, numeros as cuentas
from .models import Consulta


def origenes_usados(limite=15):
    """Las formas de llegar ya anotadas, para no escribir la misma de dos maneras."""
    filas = Consulta.objects.exclude(origen="").values("origen").annotate(veces=Count("pk"))
    return [f["origen"] for f in filas.order_by("-veces", "origen")[:limite]]


class ConsultaForm(forms.ModelForm):
    class Meta:
        model = Consulta
        fields = [
            "persona", "asunto", "contraparte", "fecha", "estado", "origen", "presupuesto",
            "proximo_contacto", "responsable", "notas",
        ]
        widgets = {
            "fecha": CampoFecha, "proximo_contacto": CampoFecha, "origen": ListaConSugerencias,
            "notas": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"].queryset = Usuario.miembros.filter(is_active=True)
        self.fields["origen"].widget.opciones = origenes_usados()
        # "Pasó a causa" solo se marca al crear la causa.
        if self.instance.estado != Consulta.Estado.CONVERTIDA:
            self.fields["estado"].choices = [
                c for c in Consulta.Estado.choices if c[0] != Consulta.Estado.CONVERTIDA
            ]


class ConsultaNuevaForm(ConsultaForm):
    """Permite cargar en el mismo paso a quien consulta por primera vez."""

    QUIEN = [("nueva", "Alguien nuevo (se carga ahora)"), ("cargada", "Alguien que ya está en Personas")]
    plantilla_campos = "consultas/_campos_nueva.html"

    quien = forms.ChoiceField(label="¿Quién consulta?", choices=QUIEN, widget=forms.RadioSelect, required=False)
    apellido = forms.CharField(label="Apellido o razón social", max_length=200, required=False)
    nombre = forms.CharField(label="Nombre", max_length=150, required=False)
    dni = forms.CharField(label="DNI", max_length=20, required=False)
    telefono = forms.CharField(label="Teléfono", max_length=50, required=False)

    field_order = ["quien", "persona", "apellido", "nombre", "dni", "telefono", "asunto"]

    def __init__(self, *args, puede_crear, **kwargs):
        super().__init__(*args, **kwargs)
        self.puede_crear = puede_crear
        self.nueva = None
        self.fields["persona"].required = False
        self.fields["persona"].label = "Persona"
        del self.fields["estado"]
        # Sin nadie cargado todavía, lo natural es cargarla acá mismo.
        self.fields["quien"].initial = "cargada" if Persona.objects.exists() else "nueva"

    def clean(self):
        datos = super().clean()
        quien = datos.get("quien")
        apellido, persona = datos.get("apellido"), datos.get("persona")
        if not quien:  # sin la pregunta (por ejemplo, sin JavaScript): se deduce de lo cargado
            if bool(persona) == bool(apellido):
                raise forms.ValidationError("Elegí una persona cargada o escribí una nueva (no ambas).")
            quien = "cargada" if persona else "nueva"
        if quien == "cargada":
            apellido = datos["apellido"] = ""
            if not persona:
                self.add_error("persona", "Elegí a la persona.")
        elif quien == "nueva":
            datos["persona"] = persona = None
            if not apellido:
                self.add_error("apellido", "Escribí el apellido o la razón social.")
        if apellido:
            if not self.puede_crear:
                raise forms.ValidationError("No tenés permiso para crear personas.")
            self.nueva = Persona(
                apellido=apellido, nombre=datos.get("nombre", ""),
                dni=solo_digitos(datos.get("dni", "")), telefono=datos.get("telefono", ""),
            )
            self.nueva.full_clean()
        return datos

    def _get_validation_exclusions(self):
        excluidos = super()._get_validation_exclusions()
        if self.nueva:  # todavía no está guardada
            excluidos.add("persona")
        return excluidos

    def save(self, commit=True):
        if self.nueva:
            self.nueva.save()
            self.instance.persona = self.nueva
        return super().save(commit)


@requiere("consultas.view_consulta")
def lista(request):
    todas = request.GET.get("todas") == "1"
    estados = Consulta.Estado.choices if todas else [
        c for c in Consulta.Estado.choices if c[0] in Consulta.ABIERTOS
    ]
    consultas = Consulta.objects.select_related("persona", "responsable")
    columnas = [
        (nombre, [c for c in consultas if c.estado == valor]) for valor, nombre in estados
    ]
    return render(request, "consultas/lista.html", {
        "columnas": columnas, "todas": todas, "hoy": timezone.localdate(),
    })


@requiere("consultas.view_consulta")
def numeros(request):
    anios = [d.year for d in Consulta.objects.dates("fecha", "year", order="DESC")]
    pedido = request.GET.get("anio", "")
    if pedido == "todos":
        anio = None
    else:
        actual = timezone.localdate().year
        # Por defecto el año en curso; si todavía no tiene consultas, el último que tenga.
        defecto = actual if actual in anios or not anios else anios[0]
        anio = next((a for a in anios if str(a) == pedido), defecto)
    consultas = Consulta.objects.order_by("fecha", "pk")
    if anio:
        consultas = consultas.filter(fecha__year=anio)
    # Quien no ve los honorarios tampoco ve cuánto se cobró.
    con_cobros = request.user.has_perms(["honorarios.view_honorario", "honorarios.view_pago"])
    totales, grupos = cuentas.calcular(consultas, con_cobros)
    return render(request, "consultas/numeros.html", {
        "anios": anios, "anio": anio, "totales": totales, "grupos": grupos,
        "con_cobros": con_cobros,
    })


@requiere("consultas.view_consulta")
def detalle(request, pk):
    consulta = get_object_or_404(Consulta.objects.select_related("persona"), pk=pk)
    avisos = []
    if request.user.has_perm("expedientes.view_expediente"):
        avisos = conflictos.revisar(consulta)
    return render(request, "consultas/detalle.html", {"consulta": consulta, "avisos": avisos})


@requiere("consultas.add_consulta")
def nueva(request):
    form = ConsultaNuevaForm(
        request.POST or None, puede_crear=request.user.has_perm("personas.add_persona"),
        initial={"responsable": request.user},
    )
    return formulario(
        request, form, titulo="Nueva consulta", exito="Consulta cargada.",
        volver=lambda c: reverse("consulta", args=[c.pk]),
    )


@requiere("consultas.change_consulta")
def editar(request, pk):
    consulta = get_object_or_404(Consulta, pk=pk)
    return formulario(
        request, ConsultaForm(request.POST or None, instance=consulta),
        titulo="Editar consulta", exito="Cambios guardados.",
        volver=reverse("consulta", args=[pk]),
    )


@requiere("consultas.delete_consulta")
def borrar(request, pk):
    consulta = get_object_or_404(Consulta, pk=pk)
    return confirmar_borrado(
        request, consulta, titulo="Borrar consulta", exito="Consulta borrada.",
        volver=reverse("consultas"),
    )


@requiere("consultas.change_consulta", "expedientes.add_expediente", "expedientes.add_parte")
def convertir(request, pk):
    """Abre la causa, suma a la persona como cliente y cierra la consulta."""
    consulta = get_object_or_404(Consulta.objects.select_related("persona"), pk=pk)
    if consulta.expediente_id:
        messages.error(request, "Esta consulta ya tiene una causa.")
        return redirect("consulta", pk=pk)
    persona = consulta.persona
    nombre = f"{persona.apellido}, {persona.nombre}" if persona.nombre else persona.apellido
    contra = f" c/ {consulta.contraparte}" if consulta.contraparte else ""
    form = ExpedienteForm(request.POST or None, initial={
        "caratula": f"{nombre}{contra} s/ {consulta.asunto}"[:300],
        "responsable": consulta.responsable, "fecha_inicio": timezone.localdate(),
        "estado": "extrajudicial",
    })

    def crear(form):
        # Se vuelve a leer bloqueada: un doble clic no abre dos causas.
        actual = Consulta.objects.select_for_update().get(pk=pk)
        if actual.expediente_id:
            return actual.expediente
        expediente = form.save()
        Parte.objects.create(expediente=expediente, persona=persona, rol=Parte.Rol.CLIENTE)
        actual.expediente = expediente
        actual.estado = Consulta.Estado.CONVERTIDA
        actual.proximo_contacto = None
        actual.save()
        return expediente

    return formulario(
        request, form, titulo="Abrir causa desde la consulta", boton="Crear causa", guardar=crear,
        exito="Causa creada. Revisá la carátula y sumá la parte contraria.",
        volver=lambda e: reverse("ficha", args=[e.pk]),
    )


@require_POST
@requiere("consultas.change_consulta")
def contactada(request, pk):
    consulta = get_object_or_404(Consulta, pk=pk)
    consulta.proximo_contacto = None
    consulta.save(update_fields=["proximo_contacto"])
    messages.success(request, "Listo. Si hay que volver a llamar, editá la fecha.")
    return redirect("consulta", pk=pk)
