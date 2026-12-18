import re
from collections import Counter
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from comun.formularios import CampoFecha, CampoHora, ListaConSugerencias
from comun.texto import normalizar
from personas.models import Persona
from usuarios.models import Usuario

from drive import servicio as servicio_drive
from .models import (
    Documento, Escrito, Expediente, Movimiento, Parte, validar_tamano,
)
from .texto_enriquecido import delta_valido
from .word import ArchivoInvalido, desde_docx


class ExpedienteForm(forms.ModelForm):
    class Meta:
        model = Expediente
        fields = [
            "caratula", "numero", "fuero", "departamento_judicial", "juzgado",
            "estado", "responsable", "fecha_inicio", "enlace_mev",
        ]
        widgets = {
            "fecha_inicio": CampoFecha,
            "departamento_judicial": forms.TextInput(attrs={"data-combo": "departamentos", "autocomplete": "off", "placeholder": "Elegí o escribí"}),
            "juzgado": forms.TextInput(attrs={"data-combo": "juzgados", "autocomplete": "off", "placeholder": "Elegí de la lista o escribí otro"}),
        }
        help_texts = {"juzgado": "La lista muestra los del fuero y departamento elegidos (Guía Judicial de la SCBA)."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        activos = Usuario.miembros.filter(is_active=True)
        if self.instance.responsable_id:
            activos = activos | Usuario.objects.filter(pk=self.instance.responsable_id)
        self.fields["responsable"].queryset = activos.order_by("last_name", "username")


class ParteForm(forms.Form):
    """Suma a la causa una persona ya cargada o una nueva."""

    rol = forms.ChoiceField(choices=Parte.Rol.choices, label="Participa como")
    persona = forms.ModelChoiceField(
        Persona.objects.all(), required=False, widget=forms.HiddenInput,
    )
    apellido = forms.CharField(label="Apellido o razón social", max_length=200, required=False)
    nombre = forms.CharField(max_length=150, required=False)
    dni = forms.CharField(label="DNI", max_length=12, required=False)
    telefono = forms.CharField(label="Teléfono", max_length=50, required=False)

    def __init__(self, *args, expediente, puede_crear, **kwargs):
        super().__init__(*args, **kwargs)
        self.expediente = expediente
        self.puede_crear = puede_crear
        self.nueva = None

    @property
    def elegida(self):
        valor = self["persona"].value()
        return Persona.objects.filter(pk=valor).first() if str(valor or "").isdigit() else None

    def clean(self):
        datos = super().clean()
        persona, apellido = datos.get("persona"), datos.get("apellido")
        if "persona" in self.errors:
            return datos
        if bool(persona) == bool(apellido):
            raise ValidationError("Elegí una persona de la búsqueda o cargá una nueva (no ambas).")
        if apellido:
            if not self.puede_crear:
                raise ValidationError("No tenés permiso para crear personas.")
            self.nueva = Persona(**{c: datos[c] for c in ("apellido", "nombre", "dni", "telefono")})
            self.nueva.full_clean()
        elif Parte.objects.filter(
            expediente=self.expediente, persona=persona, rol=datos.get("rol"),
        ).exists():
            raise ValidationError("Esa persona ya figura en la causa con ese rol.")
        return datos

    def save(self):
        persona = self.cleaned_data["persona"]
        if self.nueva:
            self.nueva.save()
            persona = self.nueva
        return Parte.objects.create(
            expediente=self.expediente, persona=persona, rol=self.cleaned_data["rol"],
        )


def claves_usadas(limite=12):
    """Las palabras clave más repetidas, para escribirlas siempre igual."""
    veces, forma = Counter(), {}
    usadas = Movimiento.objects.exclude(palabras_clave="").order_by("-pk")
    for texto in usadas.values_list("palabras_clave", flat=True)[:2000]:
        for clave in texto.split(","):
            if clave.strip():
                normal = normalizar(clave)
                veces[normal] += 1
                forma.setdefault(normal, clave.strip())
    return [forma[normal] for normal, _ in veces.most_common(limite)]


class MovimientoForm(forms.ModelForm):
    plantilla_campos = "expedientes/_campos_movimiento.html"

    class Meta:
        model = Movimiento
        fields = ["fecha", "titulo", "palabras_clave", "descripcion"]
        widgets = {
            "fecha": CampoFecha,
            "titulo": ListaConSugerencias(attrs={"autocomplete": "off"}),
            "palabras_clave": forms.TextInput(attrs={"autocomplete": "off"}),
            "descripcion": forms.Textarea(attrs={"rows": 8}),
        }
        help_texts = {
            "titulo": "Si lo dejás vacío se usa la primera línea del texto.",
            "palabras_clave": (
                "Opcional. Etiquetas para encontrarlo después, separadas por comas: "
                "por ejemplo «inscripción, oficio»."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        titulos = Movimiento.objects.exclude(titulo="").order_by("-pk")
        self.fields["titulo"].widget.opciones = list(
            dict.fromkeys(titulos.values_list("titulo", flat=True)[:300])
        )[:50]
        self.fields["titulo"].widget.attrs["autofocus"] = True
        self.claves_usadas = claves_usadas()

    def clean_palabras_clave(self):
        """Sin vacías ni repetidas, aunque difieran en mayúsculas o acentos."""
        claves = {}
        for clave in re.split(r"[,;\n]", self.cleaned_data["palabras_clave"]):
            clave = " ".join(clave.split())
            if clave:
                claves.setdefault(normalizar(clave), clave)
        return ", ".join(claves.values())

    def clean_descripcion(self):
        """Lo copiado de una página suele traer espacios raros y muchos renglones vacíos."""
        texto = self.cleaned_data["descripcion"].replace("\r\n", "\n").replace("\xa0", " ")
        texto = "\n".join(renglon.rstrip() for renglon in texto.split("\n"))
        return re.sub(r"\n{3,}", "\n\n", texto).strip()


class PegarMevForm(MovimientoForm):
    """La misma carga, pensada para pegar una actuación: primero el texto."""

    field_order = ["descripcion", "fecha", "titulo", "palabras_clave"]

    class Meta(MovimientoForm.Meta):
        labels = {"descripcion": "Texto copiado de la MEV", "fecha": "Fecha de la actuación"}
        help_texts = {
            **MovimientoForm.Meta.help_texts,
            "titulo": "Uno que después reconozcas, por ejemplo «Traslado de la pericia».",
            "descripcion": "Copialo en la MEV y pegalo acá con Ctrl+V.",
            "fecha": "La de la actuación, no la de hoy.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(self.field_order)
        self.fields["titulo"].required = True
        self.fields["titulo"].help_text = self.Meta.help_texts["titulo"]
        del self.fields["titulo"].widget.attrs["autofocus"]
        self.fields["descripcion"].widget.attrs["autofocus"] = True


class EscritoNuevoForm(forms.ModelForm):
    class Meta:
        model = Escrito
        fields = ["titulo", "fecha", "hora"]
        widgets = {
            "titulo": forms.TextInput(attrs={"autofocus": True}),
            "fecha": CampoFecha,
            "hora": CampoHora,
        }


class EscritoGuardarForm(EscritoNuevoForm):
    """Lo que manda el editor en cada guardado."""

    contenido = forms.JSONField()
    html = forms.CharField(required=False, strip=False)
    version = forms.IntegerField(min_value=1)

    def clean_contenido(self):
        contenido = self.cleaned_data["contenido"]
        if not delta_valido(contenido):
            raise ValidationError("El texto tiene un formato que no se puede guardar.")
        return contenido


class ReemplazarConWordForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo de Word (.docx)",
        widget=forms.FileInput(attrs={"accept": ".docx"}),
    )

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        if Path(archivo.name).suffix.lower() != ".docx":
            raise ValidationError(
                "Tiene que ser un .docx. Si es un .doc viejo, abrilo en Word y usá «Guardar como»."
            )
        validar_tamano(archivo)
        try:
            self.contenido, self.avisos = desde_docx(archivo)
        except ArchivoInvalido as error:
            raise ValidationError(str(error)) from error
        return archivo


class ImportarWordForm(ReemplazarConWordForm):
    titulo = forms.CharField(
        label="Título", max_length=200, required=False,
        help_text="Si lo dejás vacío se usa el nombre del archivo.",
    )
    fecha = forms.DateField(widget=CampoFecha, initial=timezone.localdate)


class VariosArchivosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariosArchivos(forms.FileField):
    widget = VariosArchivosInput

    def clean(self, data, initial=None):
        archivos = data if isinstance(data, (list, tuple)) else [data]
        return [super(VariosArchivos, self).clean(a, initial) for a in archivos]


class SubirArchivosForm(forms.Form):
    archivos = VariosArchivos(help_text="Podés elegir varios o arrastrarlos hasta acá.")
    fecha = forms.DateField(widget=CampoFecha, initial=timezone.localdate)
    titulo = forms.CharField(
        label="Título", max_length=200, required=False,
        help_text="Si lo dejás vacío se usa el nombre de cada archivo.",
    )

    def __init__(self, *args, expediente, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.expediente = expediente
        self.usuario = usuario

    def clean(self):
        """Revisa todos antes de guardar alguno."""
        datos = super().clean()
        archivos = datos.get("archivos") or []
        self.documentos = []
        try:
            servicio_drive.revisar_antes(sum(a.size for a in archivos))
        except servicio_drive.ErrorDrive as error:
            self.add_error("archivos", error)
            return datos
        for archivo in archivos:
            titulo = datos.get("titulo") or Path(archivo.name).stem[:200]
            if datos.get("titulo") and len(archivos) > 1:
                titulo = f"{titulo[:190]} ({len(self.documentos) + 1})"
            documento = Documento(
                expediente=self.expediente, titulo=titulo, archivo=archivo,
                fecha=datos.get("fecha") or timezone.localdate(), subido_por=self.usuario,
            )
            try:
                documento.full_clean()
            except ValidationError as error:
                self.add_error("archivos", f"{archivo.name}: {' '.join(error.messages)}")
            self.documentos.append(documento)
        return datos

    def save(self):
        guardados = []
        try:
            for documento in self.documentos:
                documento.save()
                guardados.append(documento)
        except Exception:
            # Si falla uno, la base vuelve atrás: los que ya subieron al Drive van a la papelera
            # para que no queden archivos sueltos (y duplicados al reintentar).
            for documento in guardados:
                try:
                    documento.archivo.storage.delete(documento.archivo.name)
                except Exception:  # noqa: BLE001 - lo importante es el error original
                    pass
            raise
        return self.documentos


class DocumentoForm(forms.ModelForm):
    """El archivo no se reemplaza: solo se corrigen el título y la fecha."""

    class Meta:
        model = Documento
        fields = ["titulo", "fecha"]
        widgets = {"fecha": CampoFecha}
