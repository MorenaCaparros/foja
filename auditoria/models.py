from django.conf import settings
from django.db import models

from estudios.actual import _actual
from estudios.base import PorEstudio


class Cambio(models.Model):
    """Quién cargó, modificó o borró algo. Las pantallas solo lo muestran."""

    class Accion(models.TextChoices):
        ALTA = "alta", "Cargó"
        CAMBIO = "cambio", "Modificó"
        BAJA = "baja", "Borró"
        BLOQUEO = "bloqueo", "Ingreso frenado"
        EXPORTACION = "exportacion", "Exportó los datos"

    # Vacío: algo que no es de un estudio, como un ingreso frenado.
    estudio = models.ForeignKey(
        "estudios.Estudio", null=True, blank=True, on_delete=models.CASCADE,
        editable=False, related_name="+",
    )
    cuando = models.DateTimeField(auto_now_add=True, db_index=True)
    # Si se siguió modificando lo mismo enseguida (guardado automático), hasta cuándo.
    hasta = models.DateTimeField(null=True, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    # El nombre queda aunque después se borre la cuenta.
    quien = models.CharField(max_length=300, blank=True)
    accion = models.CharField("qué hizo", max_length=15, choices=Accion.choices)
    modelo = models.CharField(max_length=60)
    objeto_id = models.BigIntegerField(null=True, blank=True)
    descripcion = models.CharField(max_length=300)
    # Número interno, sin relación: la línea tiene que sobrevivir a la causa.
    expediente_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    # {campo: [nombre en pantalla, antes, después]}; antes en None: solo «se modificó».
    campos = models.JSONField(default=dict, blank=True)

    objects = PorEstudio()
    todos = models.Manager()

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["modelo", "objeto_id"], name="cambio_objeto")]

    def save(self, *args, **kwargs):
        if self.estudio_id is None:
            self.estudio_id = _actual.get()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.quien} {self.get_accion_display().lower()} {self.descripcion}"
