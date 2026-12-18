import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.db.models import Q

from estudios.base import DelEstudio

from comun.texto import normalizar
from expedientes.models import EXTENSIONES_PERMITIDAS, validar_tamano


def solo_digitos(valor):
    return "".join(c for c in valor if c.isdigit())


class Persona(DelEstudio):
    """Cliente, contraparte, perito, etc. El rol se define en cada expediente."""

    class Tipo(models.TextChoices):
        HUMANA = "humana", "Persona humana"
        JURIDICA = "juridica", "Persona jurídica"

    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.HUMANA)
    nombre = models.CharField(max_length=150, blank=True)
    apellido = models.CharField("apellido o razón social", max_length=200)
    dni = models.CharField("DNI", max_length=12, blank=True)
    cuit = models.CharField("CUIT/CUIL", max_length=13, blank=True)
    email = models.EmailField(blank=True)
    telefono = models.CharField("teléfono", max_length=50, blank=True)
    domicilio = models.CharField(max_length=250, blank=True)
    domicilio_electronico = models.CharField("domicilio electrónico", max_length=150, blank=True)
    notas = models.TextField(blank=True)
    busqueda = models.TextField(editable=False, default="")
    creada = models.DateTimeField(auto_now_add=True)
    modificada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["apellido", "nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["estudio", "dni"], condition=~Q(dni=""), name="persona_dni_unico",
                violation_error_message="Ya existe una persona con ese DNI.",
            ),
            models.UniqueConstraint(
                fields=["estudio", "cuit"], condition=~Q(cuit=""), name="persona_cuit_unico",
                violation_error_message="Ya existe una persona con ese CUIT/CUIL.",
            ),
        ]

    def clean(self):
        # Se guardan solo los dígitos: "20.123.456" y "20123456" son el mismo DNI.
        self.dni = solo_digitos(self.dni)
        self.cuit = solo_digitos(self.cuit)

    def save(self, *args, **kwargs):
        self.clean()
        self.busqueda = normalizar(f"{self.apellido} {self.nombre} {self.dni} {self.cuit}")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "busqueda"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.apellido}, {self.nombre}" if self.nombre else self.apellido


def ruta_de_persona(archivo, nombre):
    # Como en las causas: nombre al azar en disco. En la web va a la carpeta del cliente en Drive.
    extension = Path(nombre).suffix.lower()
    return f"personas/e{archivo.estudio_id}/{archivo.persona_id}/{uuid.uuid4().hex}{extension}"


class ArchivoPersona(DelEstudio):
    """Un archivo de una persona que no es de una causa: DNI, poder, recibos."""

    persona = models.ForeignKey(Persona, on_delete=models.PROTECT, related_name="archivos")
    titulo = models.CharField("título", max_length=200)
    archivo = models.FileField(
        upload_to=ruta_de_persona, max_length=255,
        validators=[FileExtensionValidator(EXTENSIONES_PERMITIDAS), validar_tamano],
    )
    nombre_original = models.CharField(max_length=255, editable=False)
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="+",
    )
    creado = models.DateTimeField("subido el", auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "archivo de la persona"
        verbose_name_plural = "archivos de la persona"

    def save(self, *args, **kwargs):
        if self._state.adding and not self.nombre_original:
            self.nombre_original = Path(self.archivo.name).name[-255:]
        super().save(*args, **kwargs)

    def __str__(self):
        return self.titulo


@receiver(post_delete, sender=ArchivoPersona)
def borrar_archivo(sender, instance, **kwargs):
    archivo = instance.archivo
    transaction.on_commit(lambda: archivo.storage.delete(archivo.name))
