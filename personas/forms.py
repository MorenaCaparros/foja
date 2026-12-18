from pathlib import Path

from django import forms

from drive import servicio as servicio_drive
from .models import ArchivoPersona, Persona, solo_digitos


class PersonaForm(forms.ModelForm):
    # Se aceptan con puntos y guiones; se guardan solo los dígitos.
    dni = forms.CharField(label="DNI", max_length=20, required=False)
    cuit = forms.CharField(label="CUIT/CUIL", max_length=20, required=False)

    class Meta:
        model = Persona
        fields = [
            "tipo", "apellido", "nombre", "dni", "cuit", "telefono", "email",
            "domicilio", "domicilio_electronico", "notas",
        ]
        widgets = {"notas": forms.Textarea(attrs={"rows": 3})}

    def clean_dni(self):
        return solo_digitos(self.cleaned_data["dni"])

    def clean_cuit(self):
        return solo_digitos(self.cleaned_data["cuit"])


class ArchivoPersonaForm(forms.ModelForm):
    titulo = forms.CharField(
        label="Título", max_length=200, required=False,
        help_text="Si lo dejás vacío se usa el nombre del archivo.",
    )

    class Meta:
        model = ArchivoPersona
        fields = ["archivo", "titulo"]

    def __init__(self, *args, persona, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.persona = persona
        self.instance.subido_por = usuario

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        servicio_drive.revisar_antes(archivo.size)
        return archivo

    def clean_titulo(self):
        archivo = self.cleaned_data.get("archivo")
        return self.cleaned_data["titulo"] or (Path(archivo.name).stem[:200] if archivo else "")
