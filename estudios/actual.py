"""El estudio con el que se está trabajando.

Todo lo de un estudio se lee y se guarda dentro de `activar(estudio)`. Fuera de eso,
las consultas fallan en lugar de devolver datos de todos los estudios.
El middleware lo fija en cada pedido; las tareas de fondo lo fijan estudio por estudio.
"""

from contextlib import contextmanager
from contextvars import ContextVar

_actual = ContextVar("estudio_actual", default=None)


class SinEstudio(Exception):
    """Se intentó leer o guardar datos de un estudio sin decir cuál."""


def actual_id():
    estudio_id = _actual.get()
    if estudio_id is None:
        raise SinEstudio("No hay un estudio activo.")
    return estudio_id


def hay_estudio():
    return _actual.get() is not None


def fijar(estudio):
    """Fija el estudio y devuelve la marca para `soltar`. Preferir `activar`."""
    return _actual.set(getattr(estudio, "pk", estudio))


def soltar(marca):
    _actual.reset(marca)


@contextmanager
def activar(estudio):
    marca = fijar(estudio)
    try:
        yield
    finally:
        soltar(marca)


@contextmanager
def ninguno():
    """Para lo que no es de ningún estudio, como el ingreso. Ver `tests_aislamiento`."""
    marca = _actual.set(None)
    try:
        yield
    finally:
        _actual.reset(marca)
