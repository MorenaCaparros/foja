from decimal import Decimal

from django import forms
from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from comun.formularios import CampoFecha, ListaConSugerencias
from comun.vistas import confirmar_borrado, formulario, requiere
from drive import servicio as servicio_drive
from expedientes.models import Documento, Expediente, validar_tamano
from personas.models import Persona

from .models import PESOS, Gasto, Honorario, Pago, ValorOficial, ValorUnidad, a_pesos, convertir, valor_vigente


def unidades_cargadas():
    usadas = ValorUnidad.objects.values_list("unidad", flat=True)
    oficiales = ValorOficial.objects.values_list("unidad", flat=True)
    return sorted({"JUS", PESOS, *usadas, *oficiales})


class HonorarioForm(forms.ModelForm):
    class Meta:
        model = Honorario
        fields = ["persona", "concepto", "fecha", "unidad", "cantidad", "notas"]
        widgets = {
            "fecha": CampoFecha, "unidad": ListaConSugerencias,
            "notas": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {"unidad": "JUS, ARS (pesos) u otra unidad que hayas cargado."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unidad"].widget.opciones = unidades_cargadas()
        causa = self.instance.expediente
        if causa:
            # Primero quienes participan en la causa.
            self.fields["persona"].queryset = Persona.objects.filter(
                participaciones__expediente=causa,
            ).distinct()
            self.fields["persona"].help_text = "Personas que figuran en la causa."

    def clean_unidad(self):
        unidad = self.cleaned_data["unidad"].strip().upper()
        if unidad not in unidades_cargadas():
            raise forms.ValidationError(f"No hay ningún valor cargado para «{unidad}».")
        if self.instance.pk and unidad != self.initial.get("unidad") and self.instance.pagos.exists():
            raise forms.ValidationError("Ya hay pagos: no se puede cambiar la unidad.")
        return unidad


class ConComprobante(forms.Form):
    """Campo opcional para la foto o el PDF, que se guarda como archivo de la causa."""

    archivo = forms.FileField(
        label="Comprobante (foto o PDF)", required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.pdf"}),
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "pdf"]), validar_tamano],
    )

    def preparar_comprobante(self, usuario, expediente):
        self.usuario = usuario
        # Sin causa no hay dónde guardarlo. En la demo pública nadie sube archivos propios.
        if not expediente or settings.LEX_DEMO or not usuario.has_perm("expedientes.add_documento"):
            del self.fields["archivo"]
        elif self.instance.comprobante_id:
            self.fields["archivo"].help_text = (
                "Ya tiene uno. Si elegís otro, el anterior queda en los archivos de la causa."
            )

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        if archivo:
            try:
                servicio_drive.revisar_antes(archivo.size)
            except servicio_drive.ErrorDrive as error:
                raise forms.ValidationError(error.messages) from error
        return archivo

    def adjuntar(self, destino, expediente, concepto):
        archivo = self.cleaned_data.get("archivo")
        if archivo:
            destino.comprobante = Documento.objects.create(
                expediente=expediente, archivo=archivo, fecha=destino.fecha,
                titulo=f"Comprobante: {concepto}"[:200], subido_por=self.usuario,
            )


class PagoForm(ConComprobante, forms.ModelForm):
    unidades = forms.DecimalField(
        label="Cancela (en la unidad del honorario)", required=False,
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001"),
        help_text="Vacío: se calcula con el valor vigente el día del pago.",
    )

    class Meta:
        model = Pago
        fields = ["fecha", "pesos", "unidades", "medio", "notas"]
        widgets = {"fecha": CampoFecha}

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_comprobante(usuario, self.instance.honorario.expediente)

    def save(self):
        pago = super().save(commit=False)
        self.adjuntar(pago, pago.honorario.expediente, pago.honorario.concepto)
        pago.save()
        return pago

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("No puede ser una fecha futura.")
        return fecha

    def clean(self):
        datos = super().clean()
        fecha, pesos = datos.get("fecha"), datos.get("pesos")
        if not fecha or pesos is None:
            return datos
        honorario = self.instance.honorario
        valor = valor_vigente(honorario.unidad, fecha)
        self.instance.valor_usado = None if honorario.en_pesos else valor
        if datos.get("unidades") is None:
            if valor is None:
                raise forms.ValidationError(
                    f"No hay un valor de {honorario.unidad} cargado para esa fecha."
                )
            datos["unidades"] = convertir(pesos, valor)
        return datos


class ValorForm(forms.ModelForm):
    class Meta:
        model = ValorUnidad
        fields = ["unidad", "vigente_desde", "pesos", "norma"]
        widgets = {"vigente_desde": CampoFecha, "unidad": ListaConSugerencias}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unidad"].widget.opciones = [u for u in unidades_cargadas() if u != PESOS]

    def clean_unidad(self):
        unidad = self.cleaned_data["unidad"].strip().upper()
        if unidad == PESOS:
            raise forms.ValidationError("Los pesos no necesitan un valor.")
        return unidad


class GastoForm(ConComprobante, forms.ModelForm):
    class Meta:
        model = Gasto
        fields = ["tipo", "fecha", "persona", "concepto", "pesos"]
        widgets = {"fecha": CampoFecha, "concepto": forms.TextInput(attrs={"autofocus": True})}
        help_texts = {"concepto": "Por ejemplo: sellado, tasa de justicia o impuesto de la sucesión."}

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_comprobante(usuario, self.instance.expediente)

    def save(self):
        gasto = super().save(commit=False)
        self.adjuntar(gasto, gasto.expediente, gasto.concepto)
        gasto.save()
        return gasto


def _a_la_ficha(pk):
    return reverse("ficha", args=[pk]) + "#gastos"


@requiere("honorarios.add_gasto")
def gasto_nuevo(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    tipo = request.GET.get("tipo")
    if tipo not in Gasto.Tipo.values:
        tipo = Gasto.Tipo.PAGADO
    inicial = {"tipo": tipo, "fecha": timezone.localdate()}
    if tipo == Gasto.Tipo.RECIBIDO:
        # Lo más común: paga quien es cliente en la causa.
        cliente = expediente.partes.filter(rol="cliente").first()
        inicial["persona"] = cliente and cliente.persona_id
    form = GastoForm(
        request.POST or None, request.FILES or None, usuario=request.user,
        instance=Gasto(expediente=expediente), initial=inicial,
    )
    return formulario(
        request, form, titulo="Gastos de la causa", exito="Anotado.", volver=_a_la_ficha(pk),
    )


@requiere("honorarios.change_gasto")
def gasto_editar(request, pk):
    gasto = get_object_or_404(Gasto, pk=pk)
    return formulario(
        request, GastoForm(
            request.POST or None, request.FILES or None, usuario=request.user, instance=gasto,
        ), titulo="Editar",
        exito="Cambios guardados.", volver=_a_la_ficha(gasto.expediente_id),
    )


@requiere("honorarios.delete_gasto")
def gasto_borrar(request, pk):
    gasto = get_object_or_404(Gasto, pk=pk)
    return confirmar_borrado(
        request, gasto, titulo="Borrar", exito="Borrado.", volver=_a_la_ficha(gasto.expediente_id),
    )


def resumir(honorarios):
    """Agrega a cada uno su saldo en pesos de hoy. Devuelve (filas, total, sin_valor)."""
    hoy = timezone.localdate()
    filas = list(honorarios.select_related("persona", "expediente").prefetch_related("pagos"))
    valores, total, sin_valor = {}, Decimal(0), set()
    for h in filas:
        if h.unidad not in valores:
            valores[h.unidad] = valor_vigente(h.unidad, hoy)
        valor = valores[h.unidad]
        h.saldo_pesos = None if valor is None else a_pesos(h.saldo, valor)
        if valor is None:
            sin_valor.add(h.unidad)
        elif h.saldo > 0:
            total += h.saldo_pesos
    return filas, total, sorted(sin_valor)


@requiere("honorarios.view_honorario")
def lista(request):
    todos = request.GET.get("todos") == "1"
    filas, total, sin_valor = resumir(Honorario.objects.all())
    if not todos:
        filas = [h for h in filas if h.saldo > 0]
    from django.core.paginator import Paginator

    pagina = Paginator(filas, 30).get_page(request.GET.get("pagina"))
    return render(request, "honorarios/lista.html", {
        "honorarios": pagina.object_list, "pagina": pagina, "parametros": "todos=1" if todos else "",
        "total": total, "sin_valor": sin_valor, "ver_todos": todos,
    })


@requiere("honorarios.view_honorario")
def detalle(request, pk):
    get_object_or_404(Honorario, pk=pk)
    filas, _, sin_valor = resumir(Honorario.objects.filter(pk=pk))
    return render(request, "honorarios/detalle.html", {
        "honorario": filas[0], "sin_valor": sin_valor,
    })


def _alta(request, instancia):
    return formulario(
        request, HonorarioForm(request.POST or None, instance=instancia),
        titulo="Nuevo honorario", exito="Honorario cargado.",
        volver=lambda h: reverse("honorario", args=[h.pk]),
    )


@requiere("honorarios.add_honorario")
def nuevo(request):
    return _alta(request, Honorario())


@requiere("honorarios.add_honorario", "expedientes.view_expediente")
def nuevo_en_causa(request, pk):
    return _alta(request, Honorario(expediente=get_object_or_404(Expediente, pk=pk)))


@requiere("honorarios.change_honorario")
def editar(request, pk):
    honorario = get_object_or_404(Honorario, pk=pk)
    return formulario(
        request, HonorarioForm(request.POST or None, instance=honorario),
        titulo="Editar honorario", exito="Cambios guardados.",
        volver=reverse("honorario", args=[pk]),
    )


@requiere("honorarios.delete_honorario")
def borrar(request, pk):
    honorario = get_object_or_404(Honorario, pk=pk)
    return confirmar_borrado(
        request, honorario, titulo="Borrar honorario y sus pagos", exito="Borrado.",
        volver=reverse("honorarios"),
    )


@requiere("honorarios.add_pago")
def pago_nuevo(request, pk):
    honorario = get_object_or_404(Honorario, pk=pk)
    return formulario(
        request, PagoForm(
            request.POST or None, request.FILES or None, usuario=request.user,
            instance=Pago(honorario=honorario),
        ), titulo="Registrar pago", exito="Pago registrado.", volver=reverse("honorario", args=[pk]),
    )


@requiere("honorarios.delete_pago")
def pago_borrar(request, pk):
    pago = get_object_or_404(Pago, pk=pk)
    return confirmar_borrado(
        request, pago, titulo="Borrar pago", exito="Pago borrado.",
        volver=reverse("honorario", args=[pago.honorario_id]),
    )


@requiere("honorarios.view_valorunidad")
def valores(request):
    from .models import ValorOficial

    oficiales = {}
    for v in ValorOficial.objects.all():
        oficiales.setdefault(v.unidad, []).append(v)
    return render(request, "honorarios/valores.html", {
        "valores": ValorUnidad.objects.all(), "oficiales": oficiales,
    })


@requiere("honorarios.add_valorunidad")
def valor_nuevo(request):
    return formulario(
        request, ValorForm(request.POST or None, initial={"vigente_desde": timezone.localdate()}),
        titulo="Nuevo valor", exito="Valor cargado.", volver=reverse("valores"),
    )


@requiere("honorarios.change_valorunidad")
def valor_editar(request, pk):
    valor = get_object_or_404(ValorUnidad, pk=pk)
    return formulario(
        request, ValorForm(request.POST or None, instance=valor), titulo="Editar valor",
        exito="Cambios guardados. Los pagos ya registrados no se recalculan.",
        volver=reverse("valores"),
    )


@requiere("honorarios.delete_valorunidad")
def valor_borrar(request, pk):
    valor = get_object_or_404(ValorUnidad, pk=pk)
    return confirmar_borrado(
        request, valor, titulo="Borrar valor", exito="Borrado.", volver=reverse("valores"),
    )
