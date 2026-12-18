"""Lo que recibe cada estudio nuevo: plazos frecuentes, reglas de caducidad y feriados.

Son copias propias: cada estudio puede corregirlas o validarlas sin tocar las de otro.
"""

from importlib import import_module

from django.apps import apps as apps_actuales
from django.db import transaction

from .actual import activar

_PLAZOS = "plazos.migrations.0002_plazos_iniciales"
_REGLAS = "caducidad.migrations.0002_reglas_iniciales"


class _Apps:
    """Imita el `apps` de las migraciones para reutilizar sus funciones de carga."""

    def get_model(self, app, modelo):
        return apps_actuales.get_model(app, modelo)


def copiar_feriados(destino_id):
    """Copia los feriados y ferias importados del estudio más antiguo que los tenga."""
    DiaInhabil = apps_actuales.get_model("agenda", "DiaInhabil")
    origen = (
        DiaInhabil.todos.exclude(origen="").exclude(estudio_id=destino_id)
        .order_by("estudio_id").values_list("estudio_id", flat=True).first()
    )
    if origen is None:
        return 0
    campos = ("tipo", "desde", "hasta", "motivo", "jurisdiccion", "departamento_judicial",
              "a_confirmar", "origen")
    copias = [
        DiaInhabil(estudio_id=destino_id, **{c: getattr(d, c) for c in campos})
        for d in DiaInhabil.todos.filter(estudio_id=origen).exclude(origen="")
    ]
    DiaInhabil.todos.bulk_create(copias)
    return len(copias)


@transaction.atomic
def sembrar(estudio):
    with activar(estudio):
        import_module(_PLAZOS).cargar(_Apps(), None)
        import_module(_REGLAS).cargar(_Apps(), None)
        copiar_feriados(estudio.pk)
