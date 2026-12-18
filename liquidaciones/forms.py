import re
from decimal import Decimal, InvalidOperation

from django import forms

from comun.formularios import CampoFecha

from . import calculo

MAXIMO_IMPORTE = Decimal("1000000000000")
MAXIMO_OTROS = 20
PRIMER_ANIO, ULTIMO_ANIO = 1950, 2100


def leer_importe(texto):
    """Acepta '1.234.567,89', '1234567,89', '1234567.89' y '$ 1.500'."""
    limpio = re.sub(r"[\s$]", "", texto)
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", limpio):
        # Acá el punto separa miles: 1.500 son mil quinientos.
        limpio = limpio.replace(".", "")
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", limpio):
        raise forms.ValidationError("Escribí un importe, por ejemplo 1.250.000,50.")
    try:
        valor = Decimal(limpio)
    except InvalidOperation:
        raise forms.ValidationError("Escribí un importe, por ejemplo 1.250.000,50.")
    if abs(valor) >= MAXIMO_IMPORTE:
        raise forms.ValidationError("El importe es demasiado grande.")
    return valor


class CampoImporte(forms.CharField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 30)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal"}))
        super().__init__(*args, **kwargs)

    def clean(self, value):
        texto = super().clean(value)
        if not texto:
            return None
        valor = leer_importe(texto)
        if valor <= 0:
            raise forms.ValidationError("Tiene que ser mayor que cero.")
        return valor


class LiquidacionForm(forms.Form):
    motivo = forms.ChoiceField(label="Cómo terminó", choices=calculo.MOTIVOS)
    ingreso = forms.DateField(
        label="Fecha de ingreso", widget=CampoFecha,
        help_text="Más rápido que el calendario: tocá el día y escribí la fecha completa (por ejemplo 15082019).",
    )
    egreso = forms.DateField(
        label="Fecha de egreso", widget=CampoFecha,
        help_text="La del despido, la renuncia o el fin de la relación.",
    )
    sueldo = CampoImporte(
        label="Último sueldo mensual bruto",
        help_text="Para preaviso, integración, días del mes y vacaciones.",
    )
    mejor_remuneracion = CampoImporte(
        label="Mejor remuneración mensual, normal y habitual", required=False,
        help_text=(
            "Base de la antigüedad. Vacío: el último sueldo. Desde el 6/3/2026 no incluye "
            "aguinaldo, vacaciones ni premios que no sean mensuales; es habitual lo cobrado "
            "al menos 6 meses del último año y lo variable se promedia."
        ),
    )
    mejor_semestre = CampoImporte(
        label="Mejor sueldo del semestre", required=False,
        help_text="Para el aguinaldo. Vacío: el último sueldo.",
    )
    tope = CampoImporte(
        label="Tope del convenio", required=False,
        help_text="El tope ya calculado (tres veces el promedio del convenio).",
    )
    aplicar_piso = forms.BooleanField(
        label="El tope no puede bajar la base de más del 67%", required=False, initial=True,
    )
    en_prueba = forms.BooleanField(label="Estaba en período de prueba", required=False)
    preaviso_otorgado = forms.BooleanField(label="Se dio el preaviso", required=False)
    vacaciones_gozadas = forms.IntegerField(
        label="Días de vacaciones de este año ya gozados", required=False,
        min_value=0, max_value=60,
    )
    incluir_mes = forms.BooleanField(
        label="Sumar los días trabajados del mes", required=False, initial=True,
    )
    sac_preaviso = forms.BooleanField(
        label="Sumar aguinaldo sobre el preaviso", required=False, initial=True,
    )
    sac_integracion = forms.BooleanField(
        label="Sumar aguinaldo sobre la integración", required=False, initial=True,
    )
    sac_vacaciones = forms.BooleanField(
        label="Sumar aguinaldo sobre las vacaciones", required=False, initial=True,
    )
    otros = forms.CharField(
        label="Otros conceptos", required=False, max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "data-renglones": ""}),
        help_text="Uno por renglón. Para restar, el importe en negativo (por ejemplo, lo ya pagado: -200.000).",
    )

    def clean_otros(self):
        salida = []
        for renglon in self.cleaned_data["otros"].splitlines():
            if not renglon.strip():
                continue
            concepto, separador, importe = renglon.rpartition(":")
            if not separador or not concepto.strip():
                raise forms.ValidationError(f"Falta «concepto: importe» en «{renglon.strip()}».")
            try:
                salida.append((concepto.strip()[:120], leer_importe(importe)))
            except forms.ValidationError:
                raise forms.ValidationError(f"Revisá el importe de «{concepto.strip()}».")
        if len(salida) > MAXIMO_OTROS:
            raise forms.ValidationError(f"Hasta {MAXIMO_OTROS} conceptos.")
        return salida

    def clean(self):
        datos = super().clean()
        ingreso, egreso = datos.get("ingreso"), datos.get("egreso")
        for campo, fecha in (("ingreso", ingreso), ("egreso", egreso)):
            if fecha and not PRIMER_ANIO <= fecha.year <= ULTIMO_ANIO:
                self.add_error(campo, "Revisá el año.")
        if not self.errors and egreso < ingreso:
            self.add_error("egreso", "No puede ser anterior al ingreso.")
        return datos

    def para_calcular(self):
        datos = dict(self.cleaned_data)
        datos["vacaciones_gozadas"] = datos["vacaciones_gozadas"] or 0
        return calculo.Datos(**datos)
