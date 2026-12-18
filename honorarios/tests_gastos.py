import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from expedientes.models import Documento, Expediente, Parte
from personas.models import Persona
from usuarios.models import Usuario

from .models import Gasto, cuenta_de_gastos


class GastosDeCausaTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", rol=Usuario.Rol.ABOGADO)
        self.causa = Expediente.objects.create(caratula="Sucesión de prueba", fuero="civil")
        self.client.force_login(self.abogada)
        self.nuevo = reverse("gasto_nuevo", args=[self.causa.pk])
        self.ficha = reverse("ficha", args=[self.causa.pk])

    def cargar(self, tipo, pesos):
        return self.client.post(self.nuevo, {
            "tipo": tipo, "fecha": "2026-11-02", "concepto": "Sellado", "pesos": pesos,
        })

    def test_recibido_menos_pagado(self):
        self.assertRedirects(self.cargar("recibido", "50000"), self.ficha + "#gastos")
        self.cargar("pagado", "12500.50")
        cuenta = cuenta_de_gastos(self.causa.gastos.all())
        self.assertEqual(cuenta["saldo"], Decimal("37499.50"))
        self.assertContains(self.client.get(self.ficha), "Queda a favor del cliente")

    def test_si_se_gasto_de_mas_avisa_cuanto_falta(self):
        self.cargar("pagado", "1000")
        self.assertEqual(cuenta_de_gastos(self.causa.gastos.all())["falta"], Decimal(1000))
        self.assertContains(self.client.get(self.ficha), "Falta que el cliente reponga")

    def test_no_acepta_importes_en_cero_o_negativos(self):
        self.cargar("pagado", "0")
        self.cargar("pagado", "-5")
        self.assertFalse(Gasto.objects.exists())

    def test_guarda_quien_pago_y_el_comprobante(self):
        persona = Persona.objects.create(nombre="Julieta", apellido="Prueba")
        Parte.objects.create(expediente=self.causa, persona=persona, rol="cliente")
        form = self.client.get(self.nuevo + "?tipo=recibido").context["form"]
        self.assertEqual(form["persona"].value(), persona.pk)
        with tempfile.TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta):
            self.client.post(self.nuevo, {
                "tipo": "recibido", "fecha": "2026-11-02", "concepto": "Impuesto sucesorio",
                "pesos": "100", "persona": persona.pk,
                "archivo": SimpleUploadedFile("foto.jpg", b"imagen de prueba"),
            })
            gasto = Gasto.objects.get()
            self.assertEqual(gasto.persona, persona)
            self.assertEqual(gasto.comprobante.expediente, self.causa)
            respuesta = self.client.get(self.ficha)
            self.assertContains(respuesta, "Pagó:")
            self.assertContains(respuesta, reverse("descargar_documento", args=[gasto.comprobante_id]))

    def test_no_acepta_otro_tipo_de_archivo(self):
        self.client.post(self.nuevo, {
            "tipo": "pagado", "fecha": "2026-11-02", "concepto": "Sellado", "pesos": "1",
            "archivo": SimpleUploadedFile("programa.exe", b"x"),
        })
        self.assertFalse(Gasto.objects.exists())
        self.assertFalse(Documento.objects.exists())

    def test_procuracion_no_ve_ni_carga_gastos(self):
        self.cargar("recibido", "100")
        self.client.force_login(Usuario.objects.create_user("proc", rol=Usuario.Rol.PROCURADOR))
        self.assertNotContains(self.client.get(self.ficha), "Gastos de la causa")
        self.assertEqual(self.cargar("pagado", "1").status_code, 403)
