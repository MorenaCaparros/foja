from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase

from . import feriados
from .models import DiaInhabil


def archivo(*filas):
    return {"mainEntity": {"itemListElement": [
        {"item": {
            "startDate": fecha, "name": nombre, "location": {"name": "Argentina"},
            "additionalProperty": {"value": tipo},
        }}
        for fecha, tipo, nombre in filas
    ]}}


FILAS = [(f"2026-{m:02}-05", "inamovible", f"Feriado {m}") for m in range(1, 11)]


class FeriadosTests(TestCase):
    def importar(self, datos, anio=2026, **opciones):
        with patch.object(feriados, "descargar", return_value=datos):
            call_command("importar_feriados", anio, stdout=StringIO(), **opciones)

    def test_omite_conmemoraciones_y_marca_los_turisticos(self):
        datos = archivo(
            *FILAS, ("2026-11-20", "no_laborable", "Conmemoración"),
            ("2026-12-07", "turistico", "Puente"),
        )
        resultado = feriados.interpretar(datos, 2026)
        self.assertEqual(len(resultado), 11)
        self.assertEqual(resultado[-1], (date(2026, 12, 7), "Puente", True))

    def test_formato_inesperado_o_incompleto_no_importa_nada(self):
        DiaInhabil.objects.create(
            tipo="feriado", motivo="Previo", desde=date(2026, 5, 1), hasta=date(2026, 5, 1),
            origen="oficial",
        )
        for datos in ({}, archivo(*FILAS[:3])):
            with self.subTest(datos=str(datos)[:30]), self.assertRaises(CommandError):
                self.importar(datos)
        self.assertEqual(DiaInhabil.objects.get().motivo, "Previo")

    def test_repetir_toma_los_cambios_y_respeta_lo_cargado_a_mano(self):
        DiaInhabil.objects.create(
            tipo="asueto", motivo="Asueto SCBA", desde=date(2026, 11, 11), hasta=date(2026, 11, 11),
        )
        self.importar(archivo(*FILAS))
        self.importar(archivo(*FILAS, ("2026-11-09", "inamovible", "Feriado nuevo")))
        self.assertEqual(DiaInhabil.objects.count(), 12)
        self.assertTrue(DiaInhabil.objects.filter(motivo="Asueto SCBA").exists())

    def test_no_duplica_una_fecha_cargada_a_mano(self):
        DiaInhabil.objects.create(
            tipo="feriado", motivo="A mano", desde=date(2026, 1, 5), hasta=date(2026, 1, 5),
        )
        self.importar(archivo(*FILAS))
        self.assertEqual(DiaInhabil.objects.filter(desde=date(2026, 1, 5)).count(), 1)

    def test_provisorio_queda_a_confirmar_y_el_oficial_lo_reemplaza(self):
        call_command("importar_feriados", 2027, provisorio=True, stdout=StringIO())
        self.assertEqual(DiaInhabil.objects.filter(a_confirmar=True).count(), 16)
        # Los trasladables van en la fecha a la que pasan, no en la original.
        self.assertFalse(DiaInhabil.objects.filter(desde=date(2027, 6, 17)).exists())
        datos = archivo(*[(f.replace("2026", "2027"), t, n) for f, t, n in FILAS])
        self.importar(datos, 2027)
        self.assertEqual(set(DiaInhabil.objects.values_list("origen", flat=True)), {"oficial"})
        with self.assertRaises(CommandError):
            call_command("importar_feriados", 2027, provisorio=True, stdout=StringIO())
