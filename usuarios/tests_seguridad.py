"""Normas de seguridad de docs/seguridad.md que se pueden probar solas."""

from django.test import TestCase, override_settings
from django.urls import reverse

from . import frenos
from .models import IntentoFallido, Usuario

CLAVE = "clave-de-prueba-larga"


class EquipoConocidoTests(TestCase):
    """Nadie deja afuera a otra persona equivocándose a propósito con su usuario."""

    def setUp(self):
        Usuario.objects.create_user("abogada", password=CLAVE, rol="abogado")

    def intentar(self, clave, equipo):
        return self.client.post(
            reverse("login"), {"username": "abogada", "password": clave}, REMOTE_ADDR=equipo,
        )

    def ataque_desde_muchas_ip(self):
        for numero in range(frenos.MAXIMO_POR_CUENTA):
            IntentoFallido.objects.create(usuario="abogada", equipo=f"203.0.113.{numero}")

    def test_un_navegador_donde_ya_entro_no_queda_afuera(self):
        self.intentar(CLAVE, "192.168.0.10")
        self.assertIn(frenos.COOKIE_EQUIPO, self.client.cookies)
        cookie = self.client.cookies[frenos.COOKIE_EQUIPO]
        self.assertTrue(cookie["httponly"])
        self.assertNotIn("abogada", cookie.value)  # lleva una huella, no el usuario
        self.client.post(reverse("logout"))
        self.ataque_desde_muchas_ip()
        self.intentar(CLAVE, "192.168.0.10")
        self.assertIn("_auth_user_id", self.client.session)

    def test_un_navegador_nuevo_si_queda_frenado(self):
        self.ataque_desde_muchas_ip()
        self.assertContains(self.intentar(CLAVE, "192.168.0.10"), "Demasiados intentos")

    def test_la_cookie_de_otra_cuenta_no_sirve(self):
        Usuario.objects.create_user("otra", password=CLAVE, rol="abogado")
        self.client.post(reverse("login"), {"username": "otra", "password": CLAVE})
        self.client.post(reverse("logout"))
        self.ataque_desde_muchas_ip()
        self.assertContains(self.intentar(CLAVE, "192.168.0.10"), "Demasiados intentos")

    def test_una_cookie_inventada_no_sirve(self):
        self.client.cookies[frenos.COOKIE_EQUIPO] = "inventada"
        self.ataque_desde_muchas_ip()
        self.assertContains(self.intentar(CLAVE, "192.168.0.10"), "Demasiados intentos")


class CabecerasTests(TestCase):
    def test_las_pantallas_con_datos_no_quedan_guardadas_en_el_navegador(self):
        self.client.force_login(Usuario.objects.create_user("a", password=CLAVE, rol="abogado"))
        respuesta = self.client.get(reverse("inicio"))
        self.assertIn("no-store", respuesta["Cache-Control"])
        self.assertEqual(respuesta["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIn("frame-ancestors 'none'", respuesta["Content-Security-Policy"])
        self.assertIn("payment=()", respuesta["Permissions-Policy"])

    def test_las_claves_cortas_no_se_aceptan(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            validate_password("Corta-9x!")
        validate_password("una frase larga de clave")


class SecurityTxtTests(TestCase):
    @override_settings(LEX_CONTACTO_SEGURIDAD="mailto:seguridad@ejemplo.test")
    def test_dice_a_donde_avisar_una_falla(self):
        respuesta = self.client.get("/.well-known/security.txt")
        self.assertEqual(respuesta.status_code, 200)
        texto = respuesta.content.decode()
        self.assertIn("Contact: mailto:seguridad@ejemplo.test", texto)
        self.assertRegex(texto, r"Expires: \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")

    @override_settings(LEX_CONTACTO_SEGURIDAD="")
    def test_sin_contacto_no_publica_nada(self):
        self.assertEqual(self.client.get("/.well-known/security.txt").status_code, 404)
