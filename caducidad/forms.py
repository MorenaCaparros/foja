from django import forms
from django.db.models import Q
from django.utils import timezone

from comun.formularios import CampoFecha, ListaConSugerencias

from .models import Control, Regla, Suspension

CAMPOS_DEL_CALCULO = {
    "jurisdiccion", "nombre", "procede", "meses", "descuenta_ferias", "dias_intimacion",
}


def _distintos(campo):
    return [v for v in Regla.objects.order_by(campo).values_list(campo, flat=True).distinct() if v]


def jurisdicciones():
    return list(
        Regla.objects.order_by("jurisdiccion").values_list("jurisdiccion", flat=True).distinct()
    )


class ReglaForm(forms.ModelForm):
    class Meta:
        model = Regla
        fields = [
            "jurisdiccion", "nombre", "procede", "meses", "descuenta_ferias",
            "dias_intimacion", "norma", "notas", "activa",
        ]
        widgets = {
            "jurisdiccion": ListaConSugerencias, "nombre": ListaConSugerencias, "norma": ListaConSugerencias,
            "notas": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["jurisdiccion"].widget.opciones = jurisdicciones()
        # Tipos de proceso y normas ya cargados (los precargados vienen de la investigación).
        self.fields["nombre"].widget.opciones = _distintos("nombre")
        self.fields["norma"].widget.opciones = _distintos("norma")

    def save(self, commit=True):
        # Si cambia algo que afecta el cálculo, hay que volver a validarla.
        if CAMPOS_DEL_CALCULO & set(self.changed_data):
            self.instance.validada_por = None
            self.instance.validada_el = None
        return super().save(commit)


def no_futura(fecha):
    if fecha and fecha > timezone.localdate():
        raise forms.ValidationError("No puede ser una fecha futura.")
    return fecha


class ControlForm(forms.ModelForm):
    class Meta:
        model = Control
        fields = [
            "regla", "referencia", "ultimo_acto", "acto", "intimada_el", "reactivada",
            "cerrado", "notas",
        ]
        widgets = {
            "ultimo_acto": CampoFecha, "intimada_el": CampoFecha,
            "notas": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        disponibles = Q(activa=True)
        if self.instance.regla_id:
            disponibles |= Q(pk=self.instance.regla_id)
        self.fields["regla"].queryset = Regla.objects.filter(disponibles)
        ultimo = self.instance.expediente.movimientos.order_by("-fecha").first()
        if ultimo:
            self.fields["ultimo_acto"].help_text = (
                f"Último movimiento cargado: {ultimo.fecha:%d/%m/%Y}. "
                "Confirmá que haya impulsado el proceso."
            )

    def clean_ultimo_acto(self):
        return no_futura(self.cleaned_data["ultimo_acto"])

    def clean_intimada_el(self):
        return no_futura(self.cleaned_data["intimada_el"])


class ActoForm(forms.Form):
    fecha = forms.DateField(label="Fecha del acto que impulsa", widget=CampoFecha)
    acto = forms.CharField(label="Cuál fue", max_length=200)

    def __init__(self, *args, control, **kwargs):
        super().__init__(*args, **kwargs)
        self.control = control

    def clean_fecha(self):
        fecha = no_futura(self.cleaned_data["fecha"])
        if fecha < self.control.ultimo_acto:
            raise forms.ValidationError(
                "Es anterior al acto ya registrado. Para corregirlo, editá el control."
            )
        return fecha

    def save(self):
        control = self.control
        control.ultimo_acto = self.cleaned_data["fecha"]
        control.acto = self.cleaned_data["acto"]
        if control.intimada_el:
            control.intimada_el, control.reactivada = None, True
        control.save()
        return control


class SuspensionForm(forms.ModelForm):
    class Meta:
        model = Suspension
        fields = ["desde", "hasta", "motivo"]
        widgets = {"desde": CampoFecha, "hasta": CampoFecha}
