from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from usuarios import frenos
from usuarios.models import Usuario


class IngresoForm(AuthenticationForm):
    def clean(self):
        if frenos.frenado(self.request, self.cleaned_data.get("username")):
            raise forms.ValidationError(
                f"Demasiados intentos fallidos. Esperá {frenos.MINUTOS} minutos y probá de nuevo."
            )
        return super().clean()


class PrimerUsuarioForm(UserCreationForm):
    first_name = forms.CharField(label="Nombre", max_length=150)
    last_name = forms.CharField(label="Apellido", max_length=150, required=False)

    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "username")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Django enfoca el usuario, que acá no es el primer campo.
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["first_name"].widget.attrs["autofocus"] = True


class CopiaForm(forms.Form):
    carpeta = forms.CharField(
        label="Carpeta para la segunda copia", required=False, max_length=400,
        help_text=(
            "Un disco externo o una carpeta que se sincronice con la nube, por ejemplo "
            "E:\\Backups. Dejarla vacía para no copiar."
        ),
    )

    def clean_carpeta(self):
        texto = self.cleaned_data["carpeta"].strip().strip('"')
        if not texto:
            return ""
        carpeta = Path(texto)
        if not carpeta.is_absolute() or not carpeta.is_dir():
            raise forms.ValidationError("Esa carpeta no existe. Copiala desde el Explorador.")
        if carpeta.resolve().is_relative_to(Path(settings.LEX_DATOS).resolve()):
            raise forms.ValidationError(
                "Está dentro de los datos del sistema: no serviría como segunda copia."
            )
        return str(carpeta)
