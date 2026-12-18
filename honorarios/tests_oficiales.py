from datetime import date
from decimal import Decimal

from django.test import TestCase

from . import oficiales
from .models import ValorOficial, ValorUnidad, valor_vigente

PAGINA = """<p>Valor del JUS conforme art. 9 de la Ley N&ordm; 14.967 &nbsp;JUS arancelario decreto-ley 8904/77
A partir del 1&ordm; de enero de 2027: $&nbsp;58.000- A partir del 1&ordm; de enero de 2027: $&nbsp;39.600-
A partir del 1&ordm; de noviembre de 2026: $&nbsp;56.426- A partir del 1&ordm; noviembre de 2026: $ 38.561-</p>"""


class ValoresOficialesTests(TestCase):
    def test_vienen_cargados_desde_la_migracion(self):
        self.assertEqual(valor_vigente("JUS", date(2026, 11, 15)), Decimal("56426"))
        self.assertEqual(valor_vigente("UMA", date(2026, 10, 15)), Decimal("110381"))

    def test_lee_el_jus_de_la_ley_14967_y_no_el_del_decreto(self):
        self.assertEqual(oficiales.leer_jus(PAGINA)[date(2027, 1, 1)], Decimal("58000"))

    def test_agrega_solo_lo_nuevo_y_razonable(self):
        self.assertEqual(oficiales.actualizar_jus(lambda: PAGINA), [date(2027, 1, 1)])
        self.assertEqual(oficiales.actualizar_jus(lambda: PAGINA), [])
        raro = PAGINA.replace("58.000", "580.000").replace("enero de 2027", "febrero de 2027", 1)
        self.assertEqual(oficiales.actualizar_jus(lambda: raro), [])

    def test_el_valor_propio_del_estudio_tiene_prioridad(self):
        ValorUnidad.objects.create(unidad="JUS", vigente_desde=date(2026, 11, 1), pesos=Decimal("1000"))
        self.assertEqual(valor_vigente("JUS", date(2026, 11, 20)), Decimal("1000"))
        ValorOficial.objects.create(unidad="JUS", vigente_desde=date(2026, 12, 1), pesos=Decimal("57000"))
        self.assertEqual(valor_vigente("JUS", date(2026, 12, 2)), Decimal("57000"))
