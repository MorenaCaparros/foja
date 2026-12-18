from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models

from estudios.actual import _actual
from estudios.base import EstudioActivo


class Miembros(UserManager):
    """Las personas del estudio activo. Para listas y desplegables."""

    def get_queryset(self):
        return super().get_queryset().filter(
            membresias__estudio_id=EstudioActivo(), membresias__activa=True,
        )


class Usuario(AbstractUser):
    """Una cuenta. El rol depende del estudio: ver `estudios.Membresia`."""

    class Rol(models.TextChoices):
        ADMIN = "admin", "Administrador/a (socio/a)"
        ABOGADO = "abogado", "Abogado/a"
        PROCURADOR = "procurador", "Procurador/a"
        ADMINISTRATIVO = "administrativo", "Administrativo/a"

    # Cuenta de Google con la que puede ingresar (el identificador fijo de Google, no el
    # correo, que puede cambiar). Ver google_ingreso.py.
    google_sub = models.CharField(max_length=255, null=True, blank=True, unique=True, editable=False)
    # El correo se probó (enlace de confirmación o Google). Solo así se une solo con Google:
    # si no, cualquiera podría crear una cuenta con el correo de otra persona y esperarla.
    correo_confirmado = models.BooleanField(default=False, editable=False)
    # Verificación en dos pasos (ver segundo_paso.py).
    segundo_activo = models.BooleanField("verificación en dos pasos", default=False, editable=False)
    segundo_secreto = models.CharField(max_length=64, blank=True, editable=False)
    segundo_ultimo_paso = models.BigIntegerField(default=0, editable=False)
    segundo_recuperacion = models.JSONField(default=list, blank=True, editable=False)

    objects = UserManager()  # todas las cuentas: para el ingreso
    miembros = Miembros()

    def __str__(self):
        return self.get_full_name() or self.username

    def _get_session_auth_hash(self, secret=None):
        # Las sesiones abiertas se cierran también al vincular o desvincular Google y al
        # prender o apagar los dos pasos, no solo al cambiar la clave.
        from django.utils.crypto import salted_hmac

        return salted_hmac(
            "foja.usuarios.sesion",
            f"{self.password}|{self.google_sub or ''}|{int(self.segundo_activo)}",
            secret=secret, algorithm="sha256",
        ).hexdigest()

    def membresia(self, estudio_id=None):
        """La membresía activa en el estudio indicado o en el activo; None si no hay."""
        estudio_id = estudio_id or _actual.get()
        if not estudio_id or not self.pk:
            return None
        cache = self.__dict__.setdefault("_membresias", {})
        if estudio_id not in cache:
            from estudios.models import Membresia

            cache[estudio_id] = Membresia.objects.filter(
                usuario=self, estudio_id=estudio_id, activa=True,
            ).first()
        return cache[estudio_id]

    @property
    def rol(self):
        """El rol en el estudio activo ("" fuera de un estudio o sin membresía)."""
        if "_rol_nuevo" in self.__dict__:
            return self._rol_nuevo
        membresia = self.membresia()
        return membresia.rol if membresia else ""

    @rol.setter
    def rol(self, valor):
        # Se guarda en la membresía del estudio activo al guardar la cuenta.
        self._rol_nuevo = valor or ""

    def get_rol_display(self):
        return self.Rol(self.rol).label if self.rol in self.Rol.values else ""

    @property
    def es_admin(self):
        return self.rol == self.Rol.ADMIN

    def save(self, *args, **kwargs):
        rol_nuevo = self.__dict__.pop("_rol_nuevo", None)
        nueva = self._state.adding
        super().save(*args, **kwargs)
        estudio_id = _actual.get()
        if estudio_id and (nueva or rol_nuevo is not None):
            from estudios.models import Membresia

            defaults = {"activa": True} if rol_nuevo is None else {"rol": rol_nuevo, "activa": True}
            Membresia.objects.update_or_create(
                usuario=self, estudio_id=estudio_id, defaults=defaults,
            )
            self.__dict__.pop("_membresias", None)


class IntentoFallido(models.Model):
    """Una clave equivocada, para frenar a quien prueba muchas (ver frenos.py)."""

    usuario = models.CharField(max_length=150)
    equipo = models.CharField(max_length=45)
    cuando = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["equipo", "cuando"], name="intento_equipo")]
