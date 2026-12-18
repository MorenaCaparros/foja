"""Lo que hay que mirar al entrar: agenda atrasada o cercana y causas sin movimiento."""

from datetime import timedelta

from django.conf import settings
from django.db.models import DateField, Max, Q
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from expedientes.models import Expediente

from .models import DiaInhabil, Evento


def pendientes(usuario=None):
    """Devuelve (vencidos, próximos) sin cumplir. Con `usuario`, solo los suyos."""
    hoy = timezone.localdate()
    eventos = Evento.objects.filter(cumplido=False).select_related("expediente", "responsable")
    if usuario:
        eventos = eventos.filter(responsable=usuario)
    eventos = eventos.order_by("fecha", "hora", "pk")
    limite = hoy + timedelta(days=settings.LEX_DIAS_AVISO)
    return eventos.filter(fecha__lt=hoy), eventos.filter(fecha__range=(hoy, limite))


def inhabiles(desde, hasta):
    return DiaInhabil.objects.filter(desde__lte=hasta, hasta__gte=desde).order_by("desde", "pk")


def dormidas(usuario=None):
    """Causas en trámite sin movimientos en los últimos LEX_DIAS_DORMIDA días.

    Solo cuentan los movimientos: guardar un borrador o un archivo no despierta una
    causa. Si no tiene ninguno, se mide desde la fecha de inicio (o de carga).
    Es un aviso de control; no calcula plazos de caducidad.
    """
    hoy = timezone.localdate()
    causas = Expediente.objects.filter(estado=Expediente.Estado.TRAMITE)
    if usuario:
        causas = causas.filter(responsable=usuario)
    return causas.annotate(
        ultima_actividad=Coalesce(
            Max("movimientos__fecha", filter=Q(movimientos__fecha__lte=hoy)),
            "fecha_inicio",
            TruncDate("creado"),
            output_field=DateField(),
        )
    ).filter(
        ultima_actividad__lte=hoy - timedelta(days=settings.LEX_DIAS_DORMIDA),
    ).order_by("ultima_actividad", "caratula_busqueda")
