"""Avisos al celular o la computadora (Web Push), aunque Foja esté cerrada."""

from django.conf import settings
from django.db import models

from estudios.base import DelEstudio


class Suscripcion(models.Model):
    """Un equipo (celular o computadora) donde una persona activó los avisos.

    Es de la persona, no de un estudio: le llegan los avisos de todos sus estudios.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="suscripciones",
    )
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    equipo = models.CharField(max_length=120, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    ultimo_envio = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creada"]
        verbose_name = "equipo con avisos"
        verbose_name_plural = "equipos con avisos"

    def __str__(self):
        return self.equipo or "Equipo"


class Preferencia(models.Model):
    """Cuándo quiere la persona que le avisen. Sin fila, valen los valores por defecto."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferencia_avisos",
    )
    # Días de anticipación, separados por comas: 0 = el mismo día, 1 = el día anterior.
    dias_antes = models.CharField(max_length=20, default="0,1")
    hora = models.PositiveSmallIntegerField("desde qué hora", default=8)
    todo_el_estudio = models.BooleanField(
        "también lo de las demás personas del estudio", default=False,
    )

    def dias(self):
        return sorted({int(d) for d in self.dias_antes.split(",") if d.strip().isdigit()})


class Enviado(DelEstudio):
    """Para no avisar dos veces lo mismo. Si el evento cambia de fecha, se vuelve a avisar."""

    evento = models.ForeignKey("agenda.Evento", on_delete=models.CASCADE, related_name="+")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    dias_antes = models.PositiveSmallIntegerField()
    fecha = models.DateField()
    cuando = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evento", "usuario", "dias_antes", "fecha"], name="aviso_una_vez",
            ),
        ]
