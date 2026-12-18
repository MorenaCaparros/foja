from django.test import TestCase

from usuarios.models import Usuario

from . import organismos
from .models import Expediente


class CatalogoTests(TestCase):
    def test_veinte_departamentos_con_organismos(self):
        deptos = organismos.departamentos()
        self.assertEqual(len(deptos), 20)
        self.assertIn("La Plata", deptos)
        datos = organismos.para_elegir()
        self.assertTrue(datos["organismos"]["La Plata"]["civil"])
        self.assertIn("otro", datos["generales"])


class FiltrosYCatalogoTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("ana", password="clave-larga-123", rol=Usuario.Rol.ADMIN)
        self.client.force_login(self.usuario)
        Expediente.objects.create(caratula="Uno c/ Otro", fuero="civil", departamento_judicial="La Plata",
                                  juzgado="Juzgado en lo Civil y Comercial N° 5")
        Expediente.objects.create(caratula="Dos c/ Otro", fuero="civil", departamento_judicial="Quilmes",
                                  juzgado="Juzgado en lo Civil y Comercial N° 1")

    def test_catalogo_solo_con_sesion(self):
        self.assertEqual(self.client.get("/organismos.json").json()["departamentos"][0], organismos.departamentos()[0])
        self.client.logout()
        self.assertNotEqual(self.client.get("/organismos.json").status_code, 200)

    def test_filtrar_por_departamento_y_juzgado(self):
        respuesta = self.client.get("/causas/", {"departamento": "la plata"})
        self.assertContains(respuesta, "Uno c/ Otro")
        self.assertNotContains(respuesta, "Dos c/ Otro")
        respuesta = self.client.get("/causas/", {"juzgado": "N° 1"})
        self.assertContains(respuesta, "Dos c/ Otro")
        self.assertNotContains(respuesta, "Uno c/ Otro")
