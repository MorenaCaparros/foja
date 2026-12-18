"""Para las órdenes de consola, que no tienen una persona ni un estudio activos."""

from django.core.management.base import CommandError

from .actual import activar
from .models import Estudio


def agregar_opcion(parser):
    parser.add_argument("--estudio", type=int, help="Número de estudio (por defecto, todos).")


def cada_estudio(numero=None):
    """Recorre los estudios dejando activo uno por vez."""
    estudios = Estudio.objects.order_by("pk")
    if numero is not None:
        estudios = estudios.filter(pk=numero)
        if not estudios.exists():
            raise CommandError(f"No existe el estudio {numero}.")
    for estudio in estudios:
        with activar(estudio):
            yield estudio


def un_estudio(numero=None):
    """El estudio pedido; si no se pidió ninguno, el único que hay."""
    if numero is None:
        if Estudio.objects.count() != 1:
            raise CommandError("Hay varios estudios: indicá cuál con --estudio.")
        return Estudio.objects.get()
    estudio = Estudio.objects.filter(pk=numero).first()
    if estudio is None:
        raise CommandError(f"No existe el estudio {numero}.")
    return estudio
