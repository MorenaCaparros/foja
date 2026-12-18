from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .models import DiaInhabil


class DiaInhabilTests(TestCase):
    def test_rechaza_un_rango_invertido(self):
        feria = DiaInhabil(
            tipo="feria", motivo="Feria", desde=date(2027, 1, 31), hasta=date(2027, 1, 1),
        )
        with self.assertRaises(ValidationError):
            feria.full_clean()

    def test_acepta_un_solo_dia(self):
        dia = date(2026, 12, 25)
        DiaInhabil(tipo="feriado", motivo="Navidad", desde=dia, hasta=dia).full_clean()


class PantallasTests(TestCase):
    def test_las_listas_y_altas_del_panel_cargan(self):
        self.client.force_login(
            Usuario.objects.create_superuser("admin", password="clave-de-prueba")
        )
        modelos = [
            "usuarios_usuario", "personas_persona", "expedientes_expediente",
            "agenda_evento", "agenda_diainhabil",
        ]
        for modelo in modelos:
            for vista in ("changelist", "add"):
                with self.subTest(modelo=modelo, vista=vista):
                    respuesta = self.client.get(reverse(f"admin:{modelo}_{vista}"))
                    self.assertEqual(respuesta.status_code, 200)
