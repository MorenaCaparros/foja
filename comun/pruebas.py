"""Corredor de tests: deja activo un estudio de prueba durante toda la corrida.

Así los tests que no hablan de estudios siguen funcionando igual. Los que prueban el
aislamiento crean otros estudios y los activan a mano (ver estudios/tests_aislamiento.py).

También apaga el doble factor obligatorio para admins, salvo en los tests que lo prueban
(estudios/tests_miembros.py), para que el resto pueda entrar como admin sin teléfono.
"""

from django.test import override_settings
from django.test.runner import DiscoverRunner

from estudios import actual

ESTUDIO_DE_PRUEBA = "Estudio de prueba"


def estudio_de_prueba():
    from estudios.models import Estudio

    estudio = Estudio.objects.filter(nombre=ESTUDIO_DE_PRUEBA).order_by("pk").first()
    return estudio or Estudio.objects.create(nombre=ESTUDIO_DE_PRUEBA, tipo="equipo")


class Corredor(DiscoverRunner):
    def setup_databases(self, **kwargs):
        resultado = super().setup_databases(**kwargs)
        actual.fijar(estudio_de_prueba())
        return resultado

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        # Sin hilos que hablen con Google durante las pruebas.
        self._sin_doble_factor = override_settings(LEX_DOBLE_FACTOR_ADMINS=False, LEX_GOOGLE_AL_MOMENTO=False)
        self._sin_doble_factor.enable()

    def teardown_test_environment(self, **kwargs):
        self._sin_doble_factor.disable()
        super().teardown_test_environment(**kwargs)
