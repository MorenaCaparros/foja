from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from personas.models import Persona
from usuarios.models import Usuario

from .models import Expediente, Parte


class ExpedienteTests(TestCase):
    def setUp(self):
        self.persona = Persona.objects.create(apellido="Zalazar", nombre="Ana")
        self.expediente = Expediente.objects.create(caratula="Cobro de pesos", fuero="civil")
        Parte.objects.create(expediente=self.expediente, persona=self.persona, rol="cliente")
        self.admin = Usuario.objects.create_superuser("admin", password="clave-de-prueba")
        self.client.force_login(self.admin)

    def test_no_se_borra_una_persona_que_participa_en_un_expediente(self):
        with self.assertRaises(ProtectedError):
            self.persona.delete()

    def test_busqueda_por_apellido_de_una_parte(self):
        url = reverse("admin:expedientes_expediente_changelist")
        self.assertContains(self.client.get(url, {"q": "Zalazar"}), "Cobro de pesos")
        self.assertNotContains(self.client.get(url, {"q": "Inexistente"}), "Cobro de pesos")

    def test_movimiento_registra_quien_lo_cargo(self):
        datos = {
            "caratula": self.expediente.caratula, "fuero": "civil", "estado": "tramite",
            "partes-TOTAL_FORMS": "0", "partes-INITIAL_FORMS": "0",
            "movimientos-TOTAL_FORMS": "1", "movimientos-INITIAL_FORMS": "0",
            "movimientos-0-fecha": "02/11/2026",
            "movimientos-0-descripcion": "Proveído",
            "documentos-TOTAL_FORMS": "0", "documentos-INITIAL_FORMS": "0",
            "documentos-2-TOTAL_FORMS": "0", "documentos-2-INITIAL_FORMS": "0",
        }
        url = reverse("admin:expedientes_expediente_change", args=[self.expediente.pk])
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.expediente.movimientos.get().cargado_por, self.admin)
