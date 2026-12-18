import tempfile
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from expedientes.models import Expediente
from personas.models import Persona
from usuarios.models import Usuario

from .models import PESOS, Gasto, Honorario, Pago


class CobrosTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", rol=Usuario.Rol.ABOGADO)
        self.client.force_login(self.abogada)
        self.causa = Expediente.objects.create(caratula="Sucesión de prueba", fuero="civil")
        self.persona = Persona.objects.create(nombre="Julieta", apellido="Prueba")
        self.honorario = Honorario.objects.create(
            expediente=self.causa, persona=self.persona, concepto="Primera cuota",
            unidad=PESOS, cantidad=1000,
        )

    def pagar(self, honorario, **extra):
        return self.client.post(reverse("pago_nuevo", args=[honorario.pk]), {
            "fecha": "2026-11-02", "pesos": "400", **extra,
        })

    def test_el_pago_guarda_su_comprobante(self):
        with tempfile.TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta):
            self.pagar(self.honorario, archivo=SimpleUploadedFile("recibo.pdf", b"%PDF-1.4"))
            pago = Pago.objects.get()
            self.assertEqual(pago.comprobante.expediente, self.causa)
            url = reverse("descargar_documento", args=[pago.comprobante_id])
            self.assertContains(self.client.get(reverse("honorario", args=[self.honorario.pk])), url)
            self.assertContains(self.client.get(reverse("cobros")), url)

    def test_sin_causa_no_ofrece_adjuntar_pero_registra_el_pago(self):
        suelto = Honorario.objects.create(
            persona=self.persona, concepto="Consulta", unidad=PESOS, cantidad=500,
        )
        form = self.client.get(reverse("pago_nuevo", args=[suelto.pk])).context["form"]
        self.assertNotIn("archivo", form.fields)
        self.pagar(suelto)
        self.assertEqual(Pago.objects.get().honorario, suelto)

    def test_junta_honorarios_y_plata_para_gastos_sin_los_gastos_pagados(self):
        self.pagar(self.honorario)
        for tipo, pesos in (("recibido", 150), ("pagado", 90)):
            Gasto.objects.create(
                expediente=self.causa, persona=self.persona, tipo=tipo, concepto="Sellado",
                pesos=pesos, fecha=date(2026, 11, 5),
            )
        respuesta = self.client.get(reverse("cobros"))
        self.assertEqual([c.pesos for c in respuesta.context["cobros"]], [Decimal(150), Decimal(400)])
        self.assertEqual(respuesta.context["totales"], {"honorarios": 400, "gastos": 150})

    def test_filtra_por_texto_sin_acentos_y_por_fecha(self):
        self.pagar(self.honorario)
        ver = lambda consulta: len(self.client.get(reverse("cobros") + consulta).context["cobros"])
        self.assertEqual(ver("?q=sucesion julieta"), 1)
        self.assertEqual(ver("?q=otra"), 0)
        self.assertEqual(ver("?desde=2026-11-03"), 0)
        self.assertEqual(ver("?hasta=2026-02-31"), 1)  # fecha imposible: se ignora

    def test_procuracion_no_entra(self):
        self.client.force_login(Usuario.objects.create_user("proc", rol=Usuario.Rol.PROCURADOR))
        self.assertEqual(self.client.get(reverse("cobros")).status_code, 403)
