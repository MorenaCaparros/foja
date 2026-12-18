from django.db import models

from estudios.base import DelEstudio

from expedientes.texto_enriquecido import limpiar


class Modelo(DelEstudio):
    """Texto base de un escrito, con datos que se completan desde la causa."""

    class Categoria(models.TextChoices):
        ESCRITO = "escrito", "Escrito"
        CEDULA = "cedula", "Cédula"
        OFICIO = "oficio", "Oficio"
        MANDAMIENTO = "mandamiento", "Mandamiento"
        CARTA = "carta", "Carta o telegrama"
        OTRO = "otro", "Otro"

    nombre = models.CharField(max_length=150)
    categoria = models.CharField("categoría", max_length=20, choices=Categoria.choices)
    activo = models.BooleanField(default=True)
    contenido = models.JSONField(default=dict, blank=True, editable=False)
    html = models.TextField(blank=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)
    modificado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["categoria", "nombre"]

    def save(self, *args, **kwargs):
        self.html = limpiar(self.html)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre
