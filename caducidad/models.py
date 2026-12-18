from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from estudios.base import DelEstudio


class Regla(DelEstudio):
    """Un plazo de caducidad. Todo se edita desde la aplicación."""

    jurisdiccion = models.CharField("jurisdicción", max_length=80)
    nombre = models.CharField("tipo de proceso o instancia", max_length=150)
    procede = models.BooleanField("procede la caducidad", default=True)
    meses = models.PositiveSmallIntegerField(
        "meses de inactividad", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    descuenta_ferias = models.BooleanField("no cuentan las ferias judiciales", default=True)
    dias_intimacion = models.PositiveSmallIntegerField(
        "días hábiles para responder la intimación", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    norma = models.CharField(max_length=200, blank=True)
    notas = models.TextField(blank=True)
    activa = models.BooleanField(default=True)
    validada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    validada_el = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["jurisdiccion", "nombre"]
        verbose_name = "regla de caducidad"
        verbose_name_plural = "reglas de caducidad"
        constraints = [
            models.UniqueConstraint(
                fields=["estudio", "jurisdiccion", "nombre"], name="regla_unica",
                violation_error_message="Ya existe esa regla en esa jurisdicción.",
            ),
            models.CheckConstraint(
                condition=Q(procede=False) | Q(meses__isnull=False), name="regla_con_plazo",
                violation_error_message="Indicá los meses, o desmarcá que procede.",
            ),
        ]

    def __str__(self):
        plazo = f"{self.meses} meses" if self.procede else "no procede"
        return f"{self.jurisdiccion} · {self.nombre} ({plazo})"


class Control(DelEstudio):
    """Seguimiento de la caducidad en una causa (puede haber uno por instancia o incidente)."""

    expediente = models.ForeignKey(
        "expedientes.Expediente", on_delete=models.CASCADE, related_name="controles",
    )
    regla = models.ForeignKey(Regla, on_delete=models.PROTECT, related_name="controles")
    referencia = models.CharField(
        max_length=100, default="Principal", help_text="Por ejemplo: Principal, Incidente de…",
    )
    ultimo_acto = models.DateField("último acto que impulsó el proceso")
    acto = models.CharField("cuál fue ese acto", max_length=200, blank=True)
    intimada_el = models.DateField(
        "intimación notificada el", null=True, blank=True,
        help_text="Dejar vacío si no hay una intimación pendiente.",
    )
    reactivada = models.BooleanField("ya se reactivó después de una intimación", default=False)
    cerrado = models.BooleanField("dejar de controlar", default=False)
    notas = models.TextField(blank=True)
    modificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    modificado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["pk"]
        verbose_name = "control de caducidad"
        verbose_name_plural = "controles de caducidad"

    def __str__(self):
        return f"{self.referencia} — {self.expediente}"


class Suspension(DelEstudio):
    control = models.ForeignKey(Control, on_delete=models.CASCADE, related_name="suspensiones")
    desde = models.DateField()
    hasta = models.DateField(null=True, blank=True, help_text="Vacío: sigue suspendido.")
    motivo = models.CharField(max_length=200, help_text="Acuerdo de partes o resolución.")

    class Meta:
        ordering = ["desde"]
        verbose_name = "suspensión"
        verbose_name_plural = "suspensiones"
        constraints = [
            models.CheckConstraint(
                condition=Q(hasta__isnull=True) | Q(hasta__gte=F("desde")),
                name="suspension_rango_valido",
                violation_error_message="La fecha final no puede ser anterior a la inicial.",
            ),
        ]

    def __str__(self):
        hasta = f"{self.hasta:%d/%m/%Y}" if self.hasta else "sin fecha"
        return f"Suspensión desde {self.desde:%d/%m/%Y} hasta {hasta}"
