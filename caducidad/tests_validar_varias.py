from django.test import TestCase

from usuarios.models import Usuario

from .models import Regla


class ValidarVariasTests(TestCase):
    def setUp(self):
        self.reglas = [Regla.objects.create(jurisdiccion="Prueba", nombre=f"Proceso {i}", meses=6) for i in range(3)]

    def entrar(self, rol):
        usuario = Usuario.objects.create_user(f"u-{rol}", password="clave-larga-123", rol=rol)
        self.client.force_login(usuario)
        return usuario

    def test_valida_solo_las_elegidas(self):
        abogada = self.entrar(Usuario.Rol.ABOGADO)
        self.client.post("/reglas/validar/", {"ids": [self.reglas[0].pk, self.reglas[1].pk, "x"]})
        validadas = set(Regla.objects.exclude(validada_el=None).values_list("pk", flat=True))
        self.assertEqual(validadas, {self.reglas[0].pk, self.reglas[1].pk})
        self.assertEqual(Regla.objects.get(pk=self.reglas[0].pk).validada_por, abogada)

    def test_un_procurador_no_valida(self):
        self.entrar(Usuario.Rol.PROCURADOR)
        self.client.post("/reglas/validar/", {"ids": [r.pk for r in self.reglas]})
        self.assertFalse(Regla.objects.exclude(validada_el=None).exists())

    def test_la_pantalla_ofrece_seleccionar_todas(self):
        self.entrar(Usuario.Rol.ABOGADO)
        self.assertContains(self.client.get("/reglas/"), "data-seleccionar-todos")
