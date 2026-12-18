from itertools import groupby

from django import forms

from comun.formularios import CampoFecha, ListaConSugerencias
from expedientes.models import Expediente

from . import calculo
from .models import MAXIMO_DIAS, Plazo

MAXIMO_KM = 5000
MAXIMO_ENTRE = 366 * 5
CAMPOS_DEL_CALCULO = {"fuero", "nombre", "dias", "desde", "norma"}


def departamentos():
    from agenda.models import DiaInhabil

    usados = set()
    for modelo in (Expediente, DiaInhabil):
        usados.update(
            modelo.objects.exclude(departamento_judicial="")
            .order_by().values_list("departamento_judicial", flat=True).distinct()
        )
    return sorted(usados)


def fecha_razonable(fecha):
    if fecha and not calculo.PRIMER_ANIO <= fecha.year <= calculo.ULTIMO_ANIO:
        raise forms.ValidationError("Revisá el año.")
    return fecha


class SelectorDePlazo(forms.Select):
    """Cada opción lleva sus días, para completar el campo al elegirla."""

    def create_option(self, name, value, *args, **kwargs):
        opcion = super().create_option(name, value, *args, **kwargs)
        plazo = getattr(value, "instance", None)
        if plazo:
            opcion["attrs"]["data-dias"] = plazo.dias
        return opcion


class CampoPlazo(forms.ModelChoiceField):
    widget = SelectorDePlazo

    def label_from_instance(self, plazo):
        return f"{plazo.nombre} · {plazo.dias} días"


class ConDepartamento(forms.Form):
    departamento = forms.CharField(
        label="Departamento judicial", max_length=80, required=False,
        widget=ListaConSugerencias,
        help_text="Para tener en cuenta los asuetos locales.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["departamento"].widget.opciones = departamentos()


class VencimientoForm(ConDepartamento):
    plazo = CampoPlazo(
        Plazo.objects.none(), label="Plazo frecuente", required=False,
        empty_label="Otro (escribir los días)",
    )
    dias = forms.IntegerField(label="Días", min_value=1, max_value=MAXIMO_DIAS, required=False)
    unidad = forms.ChoiceField(label="Se cuentan", choices=calculo.UNIDADES, required=False)
    notificacion = forms.ChoiceField(label="Notificación", choices=calculo.NOTIFICACIONES)
    fecha = forms.DateField(
        label="Fecha", widget=CampoFecha,
        help_text="Electrónica: cuando quedó disponible. Cédula: cuando se entregó.",
    )
    kilometros = forms.IntegerField(
        label="Distancia al juzgado (km)", min_value=0, max_value=MAXIMO_KM, required=False,
        help_text="Solo si corresponde ampliar el plazo (art. 158 CPCC).",
    )

    field_order = [
        "plazo", "dias", "unidad", "notificacion", "fecha", "departamento", "kilometros",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["plazo"]
        campo.queryset = Plazo.objects.filter(activo=True)
        vacio = [("", campo.empty_label)]
        grupos = [
            (Plazo.Fuero(fuero).label, [campo.choices.choice(p) for p in lista])
            for fuero, lista in groupby(campo.queryset, key=lambda p: p.fuero)
        ]
        campo.widget.choices = vacio + grupos

    def clean(self):
        datos = super().clean()
        plazo = datos.get("plazo")
        if not datos.get("dias") and "dias" not in self.errors:
            if plazo:
                datos["dias"] = plazo.dias
            else:
                self.add_error("dias", "Escribí los días o elegí un plazo frecuente.")
        datos["unidad"] = datos.get("unidad") or calculo.HABIL
        fecha_razonable(datos.get("fecha"))
        return datos


class AtrasForm(ConDepartamento):
    fecha = forms.DateField(
        label="Fecha de referencia", widget=CampoFecha,
        help_text="Por ejemplo, la de la audiencia.",
    )
    dias = forms.IntegerField(label="Días hábiles antes", min_value=1, max_value=MAXIMO_DIAS)

    field_order = ["fecha", "dias", "departamento"]

    def clean_fecha(self):
        return fecha_razonable(self.cleaned_data["fecha"])


class EntreForm(ConDepartamento):
    desde = forms.DateField(label="Desde", widget=CampoFecha, help_text="Ese día no se cuenta.")
    hasta = forms.DateField(label="Hasta", widget=CampoFecha, help_text="Ese día sí.")

    field_order = ["desde", "hasta", "departamento"]

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde and hasta:
            fecha_razonable(desde)
            fecha_razonable(hasta)
            if hasta <= desde:
                self.add_error("hasta", "Tiene que ser posterior a la fecha inicial.")
            elif (hasta - desde).days > MAXIMO_ENTRE:
                self.add_error("hasta", "El período no puede superar cinco años.")
        return datos


class PlazoForm(forms.ModelForm):
    class Meta:
        model = Plazo
        fields = ["fuero", "nombre", "dias", "desde", "norma", "notas", "activo"]
        widgets = {"notas": forms.Textarea(attrs={"rows": 3})}

    def save(self, commit=True):
        # Si cambia algo que afecta el cálculo, hay que volver a validarlo.
        if CAMPOS_DEL_CALCULO & set(self.changed_data):
            self.instance.validado_por = None
            self.instance.validado_el = None
        return super().save(commit)
