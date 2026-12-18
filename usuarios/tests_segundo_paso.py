import base64
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from auditoria.models import Cambio
from respaldos.exportar import _usuarios

from . import frenos, segundo_paso
from .models import Usuario

CLAVE = "clave-de-prueba"


class CodigoTests(TestCase):
    def test_valores_de_la_rfc_6238(self):
        secreto = base64.b32encode(b"12345678901234567890").decode()
        for ahora, esperado in [(59, "287082"), (1111111109, "081804"), (2000000000, "279037")]:
            self.assertEqual(segundo_paso.codigo(secreto, ahora // 30), esperado)

    def test_tolera_un_periodo_de_diferencia_y_no_repite(self):
        secreto = segundo_paso.nuevo_secreto()
        anterior = segundo_paso.codigo(secreto, 99)
        self.assertEqual(segundo_paso.verificar(secreto, anterior, ahora=100 * 30), 99)
        self.assertIsNone(segundo_paso.verificar(secreto, anterior, usado=99, ahora=100 * 30))
        viejo = segundo_paso.codigo(secreto, 98)
        self.assertIsNone(segundo_paso.verificar(secreto, viejo, ahora=100 * 30))

    def test_rechaza_cualquier_cosa(self):
        secreto = segundo_paso.nuevo_secreto()
        for texto in ("", "abc", "1234567", "１２３４５６", None):
            self.assertIsNone(segundo_paso.verificar(secreto, texto))


class IngresoTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("abogada", password=CLAVE, rol="abogado")
        self.secreto = segundo_paso.nuevo_secreto()
        self.recuperacion = segundo_paso.activar(self.usuario, self.secreto, 0)

    def clave(self, **extra):
        return self.client.post(
            reverse("login"), {"username": "abogada", "password": CLAVE, **extra},
        )

    def mandar(self, codigo):
        return self.client.post(reverse("segundo_paso"), {"codigo": codigo})

    def actual(self):
        return segundo_paso.codigo(self.secreto, segundo_paso.paso_actual())

    def adentro(self):
        return "_auth_user_id" in self.client.session

    def test_la_clave_sola_no_alcanza(self):
        self.assertRedirects(self.clave(), reverse("segundo_paso"))
        self.assertFalse(self.adentro())
        self.assertEqual(self.client.get(reverse("lista")).status_code, 302)

    def test_con_el_codigo_entra_y_va_adonde_queria(self):
        self.client.post(
            f"{reverse('login')}?next=/causas/", {"username": "abogada", "password": CLAVE},
        )
        self.assertRedirects(self.mandar(self.actual()), "/causas/")
        self.assertTrue(self.adentro())

    def test_no_redirige_afuera(self):
        self.clave(next="https://ejemplo.invalid/")
        self.assertRedirects(self.mandar(self.actual()), reverse("inicio"))

    def test_el_mismo_codigo_no_sirve_dos_veces(self):
        codigo = self.actual()
        self.clave()
        self.mandar(codigo)
        self.client.logout()
        self.clave()
        self.assertContains(self.mandar(codigo), "no sirve")
        self.assertFalse(self.adentro())

    def test_un_codigo_de_recuperacion_sirve_una_sola_vez(self):
        self.clave()
        self.mandar(self.recuperacion[0].upper())
        self.assertTrue(self.adentro())
        self.client.logout()
        self.clave()
        self.mandar(self.recuperacion[0])
        self.assertFalse(self.adentro())

    def test_los_errores_frenan_tambien_aca(self):
        self.clave()
        for _ in range(frenos.MAXIMO):
            self.mandar("000000x")
        self.assertContains(self.mandar(self.actual()), "Demasiados intentos")
        self.assertFalse(self.adentro())

    def test_sin_pasar_por_la_clave_no_hay_pantalla(self):
        self.assertRedirects(self.mandar(self.actual()), reverse("login"))
        self.assertFalse(self.adentro())

    def test_el_paso_pendiente_vence_y_se_anula_si_cambia_la_clave(self):
        self.clave()
        sesion = self.client.session
        sesion["segundo_paso"] = {**sesion["segundo_paso"], "vence": 0}
        sesion.save()
        self.assertRedirects(self.mandar(self.actual()), reverse("login"))
        self.clave()
        self.usuario.set_password("otra-clave-distinta")
        self.usuario.save()
        self.assertRedirects(self.mandar(self.actual()), reverse("login"))
        self.assertFalse(self.adentro())

    def test_el_comando_lo_quita(self):
        call_command("quitar_segundo_paso", "abogada", stdout=StringIO())
        self.clave()
        self.assertTrue(self.adentro())

    def test_quien_administra_puede_quitarlo_desde_el_panel(self):
        admin = Usuario.objects.create_superuser("jefa", password=CLAVE)
        self.client.force_login(admin)
        self.client.post(reverse("admin:usuarios_usuario_changelist"), {
            "action": "quitar_segundo_paso", "_selected_action": [self.usuario.pk],
        })
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.segundo_activo)
        self.assertTrue(Cambio.objects.filter(descripcion__contains="quitada").exists())

    def test_la_clave_compartida_no_se_exporta_ni_queda_en_el_registro(self):
        filas = str(list(_usuarios()[1]))
        self.assertNotIn(self.secreto, filas)
        self.assertNotIn(self.secreto, str(list(Cambio.objects.values())))

    @override_settings(LEX_DEMO=True)
    def test_en_la_demo_no_se_usa(self):
        self.clave()
        self.assertTrue(self.adentro())
        self.assertEqual(self.client.get(reverse("cuenta")).status_code, 404)


class CuentaTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("abogada", password=CLAVE, rol="abogado")
        self.client.force_login(self.usuario)
        self.url = reverse("cuenta")

    def mandar(self, **datos):
        return self.client.post(self.url, datos)

    def test_activar_pide_la_clave_y_un_codigo_valido(self):
        self.assertContains(self.mandar(accion="empezar", clave="otra"), "no es correcta")
        self.assertNotIn("segundo_paso_nuevo", self.client.session)
        respuesta = self.mandar(accion="empezar", clave=CLAVE)
        self.assertContains(respuesta, "ingresando una clave")
        self.assertContains(respuesta, "<svg")
        secreto = self.client.session["segundo_paso_nuevo"]
        self.assertContains(self.mandar(accion="confirmar", codigo="x"), "no coincide")
        respuesta = self.mandar(
            accion="confirmar", codigo=segundo_paso.codigo(secreto, segundo_paso.paso_actual()),
        )
        self.assertEqual(len(respuesta.context["codigos"]), segundo_paso.RECUPERACION)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.segundo_activo)
        self.assertNotIn(respuesta.context["codigos"][0], str(self.usuario.segundo_recuperacion))
        self.assertTrue(Cambio.objects.filter(descripcion__contains="activada").exists())
        self.assertNotContains(self.client.get(self.url), respuesta.context["codigos"][0])

    def test_desactivar_pide_la_clave(self):
        segundo_paso.activar(self.usuario, segundo_paso.nuevo_secreto(), 0)
        self.client.force_login(self.usuario)  # activarla cierra las otras sesiones
        self.mandar(accion="quitar", clave="otra")
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.segundo_activo)
        self.mandar(accion="quitar", clave=CLAVE)
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.segundo_activo)
        self.assertEqual(self.usuario.segundo_secreto, "")
