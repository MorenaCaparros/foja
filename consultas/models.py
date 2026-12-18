from django.conf import settings
from django.db import models
from django.utils import timezone

from estudios.base import DelEstudio


class Consulta(DelEstudio):
    """Alguien que consultó y todavía puede o no transformarse en una causa."""

    class Estado(models.TextChoices):
        NUEVA = "nueva", "Consulta nueva"
        PRESUPUESTADA = "presupuestada", "Presupuesto enviado"
        DOCUMENTACION = "documentacion", "Esperando documentación"
        CONVERTIDA = "convertida", "Pasó a causa"
        DESCARTADA = "descartada", "No avanzó"

    ABIERTOS = (Estado.NUEVA, Estado.PRESUPUESTADA, Estado.DOCUMENTACION)

    persona = models.ForeignKey(
        "personas.Persona", on_delete=models.PROTECT, related_name="consultas",
    )
    asunto = models.CharField(max_length=200)
    contraparte = models.CharField(
        "contra quién", max_length=200, blank=True,
        help_text="Sirve para avisar de un posible conflicto de intereses.",
    )
    fecha = models.DateField("fecha de la consulta", default=timezone.localdate)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.NUEVA)
    origen = models.CharField("cómo llegó", max_length=100, blank=True)
    presupuesto = models.CharField(max_length=200, blank=True)
    proximo_contacto = models.DateField("volver a contactar el", null=True, blank=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="consultas",
    )
    notas = models.TextField(blank=True)
    expediente = models.ForeignKey(
        "expedientes.Expediente", null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="consultas",
    )

    class Meta:
        ordering = ["-fecha", "-pk"]

    def __str__(self):
        return f"{self.persona} — {self.asunto}"

    @property
    def abierta(self):
        return self.estado in self.ABIERTOS
