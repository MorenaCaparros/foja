from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import Persona


class PersonaTests(TestCase):
    def test_documentos_se_guardan_sin_puntos_ni_guiones(self):
        persona = Persona.objects.create(apellido="Pérez", dni="20.123.456", cuit="20-20123456-3")
        self.assertEqual((persona.dni, persona.cuit), ("20123456", "20201234563"))

    def test_no_permite_dni_repetido_aunque_cambie_el_formato(self):
        Persona.objects.create(apellido="Pérez", dni="20123456")
        with self.assertRaises(ValidationError):
            Persona(apellido="Gómez", dni="20.123.456").full_clean()

    def test_permite_varias_personas_sin_documento(self):
        Persona.objects.create(apellido="Uno")
        Persona(apellido="Dos").full_clean()
