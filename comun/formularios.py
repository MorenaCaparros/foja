from django import forms
from django.utils.html import format_html, format_html_join


class CampoFecha(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        # El navegador espera siempre este formato, sin importar el idioma.
        super().__init__(attrs=attrs, format="%Y-%m-%d")


class ListaConSugerencias(forms.TextInput):
    """Texto libre que sugiere valores ya usados, para no escribirlos distinto."""

    opciones = ()

    def render(self, name, value, attrs=None, renderer=None):
        lista = f"lista-{name}"
        campo = super().render(name, value, {**(attrs or {}), "list": lista}, renderer)
        opciones = format_html_join("", '<option value="{}">', ((o,) for o in self.opciones))
        return campo + format_html('<datalist id="{}">{}</datalist>', lista, opciones)


class CampoHora(forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format="%H:%M")
