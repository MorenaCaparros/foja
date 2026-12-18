"""Modelo base para todo lo que pertenece a un estudio."""

from django.db import models

from .actual import _actual, actual_id


class EstudioActivo(models.Expression):
    """El número del estudio activo, leído al ejecutar la consulta y no al armarla.

    Así los desplegables que Django arma al arrancar se filtran en cada pedido, y una
    consulta que se ejecute sin estudio activo falla.
    """

    output_field = models.BigIntegerField()

    def as_sql(self, compiler, connection):
        return "%s", [actual_id()]


class PorEstudioQuerySet(models.QuerySet):
    def bulk_create(self, objetos, *args, **kwargs):
        estudio_id = actual_id()
        for objeto in objetos:
            objeto._fijar_estudio(estudio_id)
        return super().bulk_create(objetos, *args, **kwargs)


class PorEstudio(models.Manager.from_queryset(PorEstudioQuerySet)):
    """Solo lo del estudio activo. Sin estudio activo, falla."""

    def get_queryset(self):
        return super().get_queryset().filter(estudio_id=EstudioActivo())


class DelEstudio(models.Model):
    estudio = models.ForeignKey(
        "estudios.Estudio", on_delete=models.CASCADE, editable=False, related_name="+",
    )

    # El primero es el que usa Django para formularios, búsquedas por número y relaciones.
    objects = PorEstudio()
    # Sin filtro: solo para tareas que recorren todos los estudios a sabiendas.
    todos = models.Manager()

    class Meta:
        abstract = True

    def _fijar_estudio(self, estudio_id):
        if self.estudio_id is None:
            self.estudio_id = estudio_id
        elif self.estudio_id != estudio_id:
            raise ValueError("Se intentó guardar algo de otro estudio.")

    def validate_constraints(self, exclude=None):
        # El estudio no está en los formularios, pero las restricciones "único por
        # estudio" (por ejemplo, el DNI) tienen que validarse igual.
        if self.estudio_id is None and _actual.get() is not None:
            self.estudio_id = _actual.get()
        if exclude:
            exclude = set(exclude) - {"estudio"}
        super().validate_constraints(exclude=exclude)

    def save(self, *args, **kwargs):
        activo = _actual.get()
        if activo is not None:
            self._fijar_estudio(activo)
        elif self.estudio_id is None:
            actual_id()  # falla con SinEstudio
        super().save(*args, **kwargs)
