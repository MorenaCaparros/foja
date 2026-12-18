from django.conf import settings
from django.db import models

from estudios.base import DelEstudio

# Avisos a los admins cuando el Drive se va llenando (porcentaje usado).
AVISOS_DE_CUOTA = (80, 90, 95)


class ConexionDrive(DelEstudio):
    """El Google Drive donde el estudio guarda sus archivos. Lo conecta un admin.

    Estructura en el Drive:
        Foja – <estudio>/Causas/<N° – carátula>/
        Foja – <estudio>/Clientes/<Apellido, Nombre>/
    """

    conectada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+",
    )
    cuenta = models.CharField("cuenta de Google", max_length=254, blank=True)
    token_cifrado = models.TextField(blank=True)
    carpeta_raiz = models.CharField(max_length=128, blank=True)
    carpeta_causas = models.CharField(max_length=128, blank=True)
    carpeta_clientes = models.CharField(max_length=128, blank=True)
    usado = models.BigIntegerField(default=0)
    limite = models.BigIntegerField(null=True, blank=True)  # None: sin límite
    cuota_revisada = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.TextField(blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "conexión con Google Drive"
        constraints = [models.UniqueConstraint(fields=["estudio"], name="un_drive_por_estudio")]

    @property
    def conectada(self):
        return bool(self.token_cifrado)

    @property
    def porcentaje(self):
        if not self.limite:
            return None
        return min(100, round(self.usado * 100 / self.limite))

    @property
    def aviso(self):
        """El mayor umbral superado (80, 90 o 95), o None."""
        porcentaje = self.porcentaje
        if porcentaje is None:
            return None
        superados = [umbral for umbral in AVISOS_DE_CUOTA if porcentaje >= umbral]
        return superados[-1] if superados else None

    @property
    def libre(self):
        return None if self.limite is None else max(0, self.limite - self.usado)


class CarpetaDrive(DelEstudio):
    """La carpeta de Drive de una causa o de una persona (cliente)."""

    class Tipo(models.TextChoices):
        CAUSA = "causa", "Causa"
        PERSONA = "persona", "Persona"

    tipo = models.CharField(max_length=7, choices=Tipo.choices)
    objeto_id = models.PositiveBigIntegerField()
    drive_id = models.CharField(max_length=128)
    nombre = models.CharField(max_length=255)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["estudio", "tipo", "objeto_id"], name="una_carpeta_por_objeto"),
        ]
