from django.test import TestCase, override_settings

from expedientes.models import Expediente
from usuarios.models import Usuario

from . import actual
from .models import Estudio, Membresia


@override_settings(LEX_DOBLE_FACTOR_ADMINS=False)
class DatosDeEjemploTests(TestCase):
    def setUp(self):
        with actual.ninguno():
            self.estudio = Estudio.objects.create(nombre="Estudio Vacío")
            self.ana = Usuario.objects.create_user("ana", password="clave-larga-de-prueba")
            Membresia.objects.create(estudio=self.estudio, usuario=self.ana, rol="admin")
        self.client.force_login(self.ana)

    def test_estudio_vacio_ofrece_y_carga_ejemplos(self):
        self.assertContains(self.client.get("/"), "Cargar datos de ejemplo")
        self.client.post("/estudio/ejemplo/")
        with actual.activar(self.estudio):
            self.assertTrue(Expediente.objects.exists())
            self.assertEqual(set(Expediente.objects.values_list("responsable", flat=True)), {self.ana.pk})
        self.assertNotContains(self.client.get("/"), "Cargar datos de ejemplo")
        # Una segunda vez no duplica nada.
        with actual.activar(self.estudio):
            antes = Expediente.objects.count()
        self.client.post("/estudio/ejemplo/")
        with actual.activar(self.estudio):
            self.assertEqual(Expediente.objects.count(), antes)

    def test_solo_admins(self):
        Membresia.objects.filter(usuario=self.ana).update(rol="abogado")
        self.assertEqual(self.client.post("/estudio/ejemplo/").status_code, 404)

    def test_otro_estudio_no_ve_los_ejemplos(self):
        self.client.post("/estudio/ejemplo/")
        with actual.ninguno():
            otro = Estudio.objects.create(nombre="Otro")
        with actual.activar(otro):
            self.assertFalse(Expediente.objects.exists())


class EstudioDePruebaTests(TestCase):
    def test_crea_estudio_equipo_y_datos(self):
        from unittest import mock

        from django.core.management import call_command

        from estudios import actual
        from estudios.models import Estudio
        from expedientes.models import Documento, Expediente
        from usuarios.models import Usuario

        with mock.patch("getpass.getpass", return_value="Una-clave-larga-2026"), actual.ninguno():
            call_command("estudio_de_prueba", usuario="probadora", email="p@gmail.test", nombre="Ana")
        estudio = Estudio.objects.get(nombre="Estudio de prueba (datos inventados)")
        with actual.activar(estudio):
            admin = Usuario.objects.get(username="probadora")
            self.assertTrue(admin.check_password("Una-clave-larga-2026"))
            self.assertTrue(admin.correo_confirmado)
            self.assertEqual(admin.rol, "admin")
            self.assertEqual(Usuario.miembros.count(), 4)
            self.assertTrue(Expediente.objects.filter(responsable=admin).exists())
            self.assertFalse(Documento.objects.exists())
            self.assertFalse(Usuario.objects.get(username="probadora-procurador").has_usable_password())
