import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from .base import DelEstudio

DIAS_INVITACION = 7
DIAS_PEDIDO_BAJA = 7


class Estudio(models.Model):
    class Tipo(models.TextChoices):
        INDIVIDUAL = "individual", "Trabajo solo/a"
        EQUIPO = "equipo", "Somos un estudio"

    nombre = models.CharField(max_length=150)
    class BajaDeAdmin(models.TextChoices):
        OTRO_ADMIN = "otro_admin", "La confirma otro admin (si no hay otro, decide soporte)"
        SOPORTE = "soporte", "Siempre la decide soporte"

    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.INDIVIDUAL)
    baja_de_admin = models.CharField(
        "para sacar a un admin", max_length=12, choices=BajaDeAdmin.choices,
        default=BajaDeAdmin.OTRO_ADMIN,
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


def _roles():
    from usuarios.models import Usuario

    return Usuario.Rol.choices


class Membresia(models.Model):
    """Una persona en un estudio, con su rol en ese estudio.

    Una misma cuenta puede estar en varios estudios (por ejemplo, el estudio donde trabaja
    y su estudio propio) y elige con cuál trabajar; los datos nunca se mezclan.
    """

    estudio = models.ForeignKey(Estudio, on_delete=models.CASCADE, related_name="membresias")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membresias",
    )
    rol = models.CharField(max_length=20, blank=True, choices=_roles)
    activa = models.BooleanField(default=True)
    desde = models.DateTimeField(auto_now_add=True)
    # Desde cuándo administra (vacío si no es admin). Para confirmar la salida de otro admin
    # hay que serlo desde antes del pedido: ver miembros.confirmar_baja.
    admin_desde = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["estudio__nombre"]
        verbose_name = "membresía"
        constraints = [
            models.UniqueConstraint(fields=["estudio", "usuario"], name="una_membresia_por_estudio"),
        ]

    def __str__(self):
        return f"{self.usuario} en {self.estudio} ({self.rol or 'sin rol'})"

    def save(self, *args, **kwargs):
        from usuarios.models import Usuario

        es_admin = self.rol == Usuario.Rol.ADMIN and self.activa
        if es_admin != (self.admin_desde is not None):
            self.admin_desde = timezone.now() if es_admin else None
            campos = kwargs.get("update_fields")
            if campos is not None:
                kwargs["update_fields"] = {*campos, "admin_desde"}
        super().save(*args, **kwargs)


def _codigo():
    return secrets.token_urlsafe(32)


def _vence_invitacion():
    return timezone.now() + timedelta(days=DIAS_INVITACION)


class Invitacion(DelEstudio):
    """Un enlace de un solo uso para sumarse al estudio con un rol."""

    email = models.EmailField()
    rol = models.CharField(max_length=20, choices=_roles)
    codigo = models.CharField(max_length=64, unique=True, default=_codigo, editable=False)
    invitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+",
    )
    creada = models.DateTimeField(auto_now_add=True)
    vence = models.DateTimeField(default=_vence_invitacion)
    usada = models.DateTimeField(null=True, blank=True)
    anulada = models.BooleanField(default=False)

    class Meta:
        ordering = ["-creada"]
        verbose_name = "invitación"
        verbose_name_plural = "invitaciones"

    @property
    def vigente(self):
        return not self.usada and not self.anulada and self.vence > timezone.now()

    def __str__(self):
        return f"{self.email} ({self.rol})"


def _vence_pedido():
    return timezone.now() + timedelta(days=DIAS_PEDIDO_BAJA)


class PedidoDeBaja(DelEstudio):
    """Sacar a un administrador: lo pide un admin y lo confirma otro distinto."""

    persona = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
    )
    pedido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+",
    )
    creado = models.DateTimeField(auto_now_add=True)
    vence = models.DateTimeField(default=_vence_pedido)
    confirmado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    # Sin otro admin que confirme (o si el estudio así lo eligió): decide soporte.
    para_soporte = models.BooleanField(default=False)
    resuelto = models.DateTimeField(null=True, blank=True)
    anulado = models.BooleanField(default=False)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "pedido para sacar a un administrador"
        verbose_name_plural = "pedidos para sacar administradores"

    @property
    def pendiente(self):
        # Lo que decide soporte no vence: espera a que lo resuelva.
        abierto = not self.resuelto and not self.anulado
        return abierto and (self.para_soporte or self.vence > timezone.now())
