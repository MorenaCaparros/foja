from django import forms
from django.urls import reverse
from django.utils.html import format_html
from django.contrib.auth.forms import UserCreationForm

from usuarios.models import Usuario

from .models import Estudio


class CuentaNuevaForm(UserCreationForm):
    """Datos de la persona. El correo lo pone la invitación o se pide en el registro."""

    class Meta:
        model = Usuario
        fields = ["first_name", "last_name", "username"]
        labels = {"username": "Nombre de usuario (para ingresar)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in ("first_name", "last_name"):
            self.fields[campo].required = True
        # El cursor arranca en el primer campo, no en el usuario (que va más abajo).
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["first_name"].widget.attrs["autofocus"] = True
        self.fields["acepto"] = _campo_acepto()


class RegistroForm(CuentaNuevaForm):
    email = forms.EmailField(label="Correo", help_text="Te mandamos un enlace para confirmarlo.")
    estudio = forms.CharField(label="Nombre del estudio", max_length=150)
    tipo = forms.ChoiceField(
        label="¿Cómo trabajás?", choices=Estudio.Tipo.choices, initial=Estudio.Tipo.INDIVIDUAL,
        widget=forms.RadioSelect,
    )
    # Trampa para programas que llenan formularios solos: una persona no lo ve.
    sitio = forms.CharField(required=False, widget=forms.TextInput(
        attrs={"tabindex": "-1", "autocomplete": "off"}))

    class Meta(CuentaNuevaForm.Meta):
        fields = ["first_name", "last_name", "email", "username"]

    field_order = ["first_name", "last_name", "email", "estudio", "tipo", "username",
                   "password1", "password2", "acepto"]

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class CuentaGoogleForm(forms.Form):
    """Lo que falta para crear la cuenta cuando se entra por primera vez con Google."""

    estudio = forms.CharField(label="Nombre del estudio", max_length=150)
    tipo = forms.ChoiceField(
        label="¿Cómo trabajás?", choices=Estudio.Tipo.choices, initial=Estudio.Tipo.INDIVIDUAL,
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, con_estudio=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not con_estudio:  # viene de una invitación: entra a ese estudio
            del self.fields["estudio"], self.fields["tipo"]
        else:
            self.fields["estudio"].widget.attrs["autofocus"] = True
        self.fields["acepto"] = _campo_acepto()


def _campo_acepto():
    return forms.BooleanField(
        label=format_html(
            'Leí y acepto los <a href="{}" target="_blank">términos</a> y la '
            '<a href="{}" target="_blank">política de privacidad</a>',
            reverse("terminos"), reverse("privacidad"),
        ),
        error_messages={"required": "Para crear la cuenta hay que aceptarlos."},
    )


class InvitarForm(forms.Form):
    email = forms.EmailField(label="Correo de la persona")
    rol = forms.ChoiceField(label="Rol", choices=Usuario.Rol.choices,
                            initial=Usuario.Rol.ABOGADO)


class ConfigEstudioForm(forms.ModelForm):
    class Meta:
        model = Estudio
        fields = ["nombre", "baja_de_admin"]
        widgets = {"baja_de_admin": forms.RadioSelect}
