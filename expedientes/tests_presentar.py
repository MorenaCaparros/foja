from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from usuarios.models import Usuario

from .models import Escrito, Expediente, Movimiento


class PasarAMovimientosTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", rol=Usuario.Rol.ABOGADO)
        self.causa = Expediente.objects.create(caratula="Prueba c/ Ejemplo", fuero="civil")
        self.escrito = Escrito.objects.create(
            expediente=self.causa, titulo="Demanda",
            contenido={"ops": [{"insert": "Promueve demanda.\n"}]},
        )
        self.client.force_login(self.abogada)
        self.url = reverse("escrito_presentar", args=[self.escrito.pk])
        self.ficha = reverse("ficha", args=[self.causa.pk])

    def datos(self):
        return {"fecha": "2026-11-02", "titulo": "Demanda", "descripcion": "Promueve demanda."}

    def test_propone_titulo_texto_y_fecha_de_hoy(self):
        form = self.client.get(self.url).context["form"]
        self.assertEqual(form["titulo"].value(), "Demanda")
        self.assertEqual(form["descripcion"].value(), "Promueve demanda.")
        self.assertEqual(form["fecha"].value(), timezone.localdate())
        self.assertFalse(Movimiento.objects.exists())

    def test_conserva_los_renglones(self):
        self.escrito.contenido = {"ops": [{"insert": "OFRECE PRUEBA\nDocumental.\n"}]}
        self.escrito.save()
        form = self.client.get(self.url).context["form"]
        self.assertEqual(form["descripcion"].value(), "OFRECE PRUEBA\nDocumental.")

    def test_crea_el_movimiento_y_deja_el_escrito(self):
        self.assertRedirects(self.client.post(self.url, self.datos()), self.ficha)
        movimiento = self.causa.movimientos.get()
        self.assertEqual(movimiento.escrito, self.escrito)
        self.assertEqual(movimiento.cargado_por, self.abogada)
        self.assertTrue(Escrito.objects.filter(pk=self.escrito.pk, eliminado=None).exists())

    def test_no_se_carga_dos_veces(self):
        self.client.post(self.url, self.datos())
        self.client.post(self.url, self.datos())
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_la_ficha_ofrece_pasarlo_solo_una_vez(self):
        self.assertContains(self.client.get(self.ficha), self.url)
        self.client.post(self.url, self.datos())
        respuesta = self.client.get(self.ficha)
        self.assertNotContains(respuesta, self.url)
        self.assertContains(respuesta, "en movimientos el 02/11/2026")
        solo = self.client.get(self.ficha + "?tipo=movimiento").context["items"]
        self.assertEqual(solo[0].url, reverse("escrito_ver", args=[self.escrito.pk]))

    def test_un_escrito_en_la_papelera_no_se_puede_pasar(self):
        self.escrito.eliminado = timezone.now()
        self.escrito.save()
        self.assertEqual(self.client.post(self.url, self.datos()).status_code, 404)
