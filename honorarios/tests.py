from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from expedientes.models import Expediente, Parte
from personas.models import Persona
from usuarios.models import Usuario

from .models import Honorario, Pago, ValorOficial, ValorUnidad, valor_vigente
from .views import resumir


class HonorarioTests(TestCase):
    def setUp(self):
        # Estas pruebas usan valores inventados: sin los oficiales cargados por la migración.
        ValorOficial.objects.all().delete()
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.abogada)
        self.persona = Persona.objects.create(apellido="Ríos")
        self.causa = Expediente.objects.create(caratula="Causa", fuero="civil")
        Parte.objects.create(expediente=self.causa, persona=self.persona, rol="cliente")
        ValorUnidad.objects.create(unidad="jus", vigente_desde=date(2026, 1, 1), pesos=1000)
        ValorUnidad.objects.create(unidad="JUS", vigente_desde=date(2026, 6, 1), pesos=1500)
        self.honorario = Honorario.objects.create(
            persona=self.persona, expediente=self.causa, concepto="Regulación", cantidad=10,
        )

    def pagar(self, pesos, fecha="2026-03-01", **extra):
        url = reverse("pago_nuevo", args=[self.honorario.pk])
        return self.client.post(url, {"fecha": fecha, "pesos": pesos, **extra})

    def test_toma_el_valor_vigente_a_cada_fecha(self):
        self.assertIsNone(valor_vigente("JUS", date(2025, 12, 31)))
        self.assertEqual(valor_vigente("JUS", date(2026, 5, 31)), 1000)
        self.assertEqual(valor_vigente("JUS", date(2026, 6, 1)), 1500)

    def test_cada_pago_cancela_segun_el_valor_de_su_dia(self):
        self.pagar("2000", "2026-03-01")
        self.pagar("3000", "2026-07-01")
        self.assertEqual([p.unidades for p in Pago.objects.all()], [Decimal(2), Decimal(2)])
        fila = resumir(Honorario.objects.all())[0][0]
        self.assertEqual((fila.saldo, fila.saldo_pesos), (Decimal(6), Decimal("9000.00")))

    def test_cambiar_el_valor_no_recalcula_pagos_hechos(self):
        self.pagar("2000")
        ValorUnidad.objects.filter(pesos=1000).update(pesos=4000)
        self.assertEqual(Pago.objects.get().unidades, 2)

    def test_se_puede_indicar_cuanto_cancela(self):
        self.pagar("2000", unidades="5")
        self.assertEqual(Pago.objects.get().unidades, 5)

    def test_sin_valor_cargado_no_adivina(self):
        respuesta = self.pagar("2000", "2025-01-01")
        self.assertContains(respuesta, "No hay un valor de JUS")
        self.assertFalse(Pago.objects.exists())

    def test_rechaza_importes_negativos_fechas_futuras_y_unidades_sin_valor(self):
        self.pagar("-5")
        self.pagar("5", (timezone.localdate() + timedelta(days=1)).isoformat())
        self.assertFalse(Pago.objects.exists())
        datos = {
            "persona": self.persona.pk, "concepto": "x", "fecha": "2026-01-01",
            "unidad": "UMA", "cantidad": "1",
        }
        self.assertContains(self.client.post(reverse("honorario_nuevo"), datos), "No hay ningún valor")

    def test_en_pesos_y_saldo_a_favor(self):
        pesos = Honorario.objects.create(
            persona=self.persona, concepto="Consulta", unidad="ARS", cantidad=100,
        )
        url = reverse("pago_nuevo", args=[pesos.pk])
        self.client.post(url, {"fecha": "2026-01-01", "pesos": "150"})
        self.assertEqual(Honorario.objects.get(pk=pesos.pk).saldo, Decimal("-50.00"))
        # Lo que sobra en uno no descuenta la deuda de otro.
        self.assertEqual(resumir(Honorario.objects.all())[1], Decimal("15000.00"))

    def test_los_numeros_redondos_se_leen_bien(self):
        for url in (reverse("honorarios"), reverse("honorario", args=[self.honorario.pk]),
                    reverse("ficha", args=[self.causa.pk]), reverse("valores")):
            with self.subTest(url=url):
                respuesta = self.client.get(url)
                self.assertEqual(respuesta.status_code, 200)
                self.assertNotContains(respuesta, "E+")
        self.assertContains(self.client.get(reverse("honorarios")), "10 JUS = $ 15.000,00")

    def test_procuracion_no_ve_la_plata_y_administracion_no_borra(self):
        self.client.force_login(
            Usuario.objects.create_user("proc", password="x", rol="procurador")
        )
        self.assertEqual(self.client.get(reverse("honorarios")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("ficha", args=[self.causa.pk])), "Regulación")
        self.client.force_login(
            Usuario.objects.create_user("adm", password="x", rol="administrativo")
        )
        self.assertEqual(self.pagar("100").status_code, 302)
        borrar = reverse("pago_borrar", args=[Pago.objects.get().pk])
        self.assertEqual(self.client.post(borrar).status_code, 403)
