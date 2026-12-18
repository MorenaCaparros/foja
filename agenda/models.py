from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

from estudios.base import DelEstudio


class DiaInhabil(DelEstudio):
    """Feriado, feria o asueto. Se carga como dato: no hay fechas fijas en el código."""

    class Tipo(models.TextChoices):
        FERIADO = "feriado", "Feriado"
        FERIA = "feria", "Feria judicial"
        ASUETO = "asueto", "Asueto o suspensión de términos"

    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    desde = models.DateField()
    hasta = models.DateField()
    motivo = models.CharField(max_length=200)
    jurisdiccion = models.CharField(
        "jurisdicción", max_length=80, blank=True,
        help_text="Vacío: rige en todas, como un feriado nacional.",
    )
    departamento_judicial = models.CharField(
        max_length=80, blank=True, help_text="Vacío: rige en toda la jurisdicción.",
    )
    a_confirmar = models.BooleanField(
        default=False, help_text="Fecha provisoria o que puede no suspender los plazos.",
    )
    # Vacío: cargado a mano. Los importados se reemplazan al volver a importar.
    origen = models.CharField(max_length=15, blank=True, editable=False)

    class Meta:
        ordering = ["-desde"]
        verbose_name = "día inhábil"
        verbose_name_plural = "días inhábiles"
        constraints = [
            models.CheckConstraint(
                condition=Q(hasta__gte=F("desde")), name="inhabil_rango_valido",
                violation_error_message="La fecha final no puede ser anterior a la inicial.",
            ),
        ]

    def __str__(self):
        return f"{self.motivo} ({self.desde:%d/%m/%Y} a {self.hasta:%d/%m/%Y})"


class Evento(DelEstudio):
    class Tipo(models.TextChoices):
        VENCIMIENTO = "vencimiento", "Vencimiento"
        AUDIENCIA = "audiencia", "Audiencia"
        TAREA = "tarea", "Tarea"

    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    titulo = models.CharField("título", max_length=200)
    fecha = models.DateField()
    hora = models.TimeField(null=True, blank=True)
    expediente = models.ForeignKey(
        "expedientes.Expediente", null=True, blank=True,
        on_delete=models.PROTECT, related_name="eventos",
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="eventos",
    )
    cumplido = models.BooleanField(default=False)
    notas = models.TextField(blank=True)

    class Meta:
        ordering = ["fecha", "hora"]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} - {self.titulo}"


class ConexionGoogle(DelEstudio):
    """La cuenta de Google de una persona en un estudio, con su calendario "Estudio".

    Cada persona conecta la suya. Elige si a Google van sus vencimientos o los de todo el
    estudio, y si viajan títulos y carátulas o solo el tipo y el número de causa.
    """

    class Alcance(models.TextChoices):
        MIOS = "mios", "Solo lo que tengo a cargo"
        TODO = "todo", "Todo lo del estudio"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conexiones_google",
    )
    alcance = models.CharField(max_length=4, choices=Alcance.choices, default=Alcance.MIOS)
    token_cifrado = models.TextField(blank=True)
    calendario_id = models.CharField(max_length=255, blank=True)
    sync_token = models.TextField(blank=True)
    # Por defecto no viajan nombres a Google: solo el tipo y el número de causa.
    enviar_detalle = models.BooleanField("enviar títulos y carátulas", default=False)
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.TextField(blank=True)
    en_curso_desde = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["estudio", "usuario"], name="una_conexion_por_persona"),
        ]

    @property
    def conectada(self):
        return bool(self.token_cifrado and self.calendario_id)


class EnlaceGoogle(DelEstudio):
    """Un evento de la agenda copiado en el calendario de una conexión.

    El mismo evento puede estar en el calendario de varias personas.
    """

    conexion = models.ForeignKey(ConexionGoogle, on_delete=models.CASCADE, related_name="enlaces")
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, related_name="enlaces_google")
    google_id = models.CharField(max_length=1024)
    etag = models.CharField(max_length=100, blank=True)
    huella = models.CharField(max_length=64, blank=True)
    ultimo = models.JSONField(null=True, blank=True)  # lo último que Google tenía
    origen = models.BooleanField(default=False)  # se creó en ese Google
    # Cambios hechos en Google que esperan que alguien los confirme.
    propuesto = models.JSONField(null=True, blank=True)
    borrado = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conexion", "evento"], name="un_enlace_por_calendario"),
            models.UniqueConstraint(fields=["conexion", "google_id"], name="google_id_por_calendario"),
        ]


class BorradoPendiente(DelEstudio):
    """Borrado en el sistema que todavía falta repetir en un calendario de Google."""

    conexion = models.ForeignKey(ConexionGoogle, on_delete=models.CASCADE, related_name="borrados")
    google_id = models.CharField(max_length=1024)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conexion", "google_id"], name="un_borrado_por_calendario"),
        ]


@receiver(pre_delete, sender=Evento)
def anotar_borrado(sender, instance, **kwargs):
    # Antes de borrar, mientras existen los enlaces: hay que borrarlo en cada calendario.
    for enlace in EnlaceGoogle.todos.filter(evento=instance).exclude(google_id=""):
        BorradoPendiente.todos.get_or_create(
            conexion_id=enlace.conexion_id, google_id=enlace.google_id,
            defaults={"estudio_id": enlace.estudio_id},
        )


@receiver(post_save, sender=Evento)
@receiver(post_delete, sender=Evento)
def mandar_a_google(sender, instance, **kwargs):
    from .google import sync

    sync.al_momento(instance.estudio_id)
