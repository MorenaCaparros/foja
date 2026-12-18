from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from estudios.base import DelEstudio

MAXIMO_DIAS = 365


class Plazo(DelEstudio):
    """Un plazo frecuente para elegir en la calculadora. Todo se edita desde la aplicación."""

    class Fuero(models.TextChoices):
        CIVIL = "civil", "Civil y Comercial"
        LABORAL = "laboral", "Laboral"
        OTRO = "otro", "Otro"

    fuero = models.CharField(max_length=20, choices=Fuero.choices)
    nombre = models.CharField("acto", max_length=150)
    dias = models.PositiveSmallIntegerField(
        "días hábiles",
        validators=[MinValueValidator(1), MaxValueValidator(MAXIMO_DIAS)],
    )
    desde = models.CharField(
        "desde qué acto corre", max_length=200, blank=True,
    )
    norma = models.CharField(max_length=200, blank=True)
    notas = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    validado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    validado_el = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["fuero", "nombre"]
        verbose_name = "plazo frecuente"
        verbose_name_plural = "plazos frecuentes"
        constraints = [
            models.UniqueConstraint(
                fields=["estudio", "fuero", "nombre"], name="plazo_unico",
                violation_error_message="Ya existe ese plazo en ese fuero.",
            ),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.dias} días)"
