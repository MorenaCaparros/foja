import io
import ssl
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from unittest import mock

from cryptography import x509
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from auditoria.models import Cambio
from config import instalacion
from usuarios.models import Usuario

from . import certificado, servidores
from .management.commands import abrir
from .seguridad import CookiesCifradas
from .tests import ConCarpeta

ANFITRIONES = ["localhost", "127.0.0.1", "PC-Estudio", "PC-Estudio.local", "192.168.0.20", "8.8.8.8"]


def aplicacion(entorno, responder):
    responder("200 OK", [("Content-Type", "text/plain")])
    return [entorno["wsgi.url_scheme"].encode()]


class CertificadoTests(ConCarpeta, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.autoridad = certificado.crear(self.carpeta, ANFITRIONES)

    def leer(self, ruta):
        return x509.load_pem_x509_certificate(ruta.read_bytes())

    def test_no_queda_la_clave_de_la_autoridad(self):
        nombres = sorted(p.name for p in certificado.carpeta(self.carpeta).iterdir())
        self.assertEqual(nombres, ["estudio-juridico.crt", "servidor.crt", "servidor.key"])
        raiz, servidor, clave = certificado.rutas(self.carpeta)
        self.assertNotIn(b"PRIVATE KEY", raiz.read_bytes())
        # La única clave guardada es la del servidor.
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        privada = load_pem_private_key(clave.read_bytes(), password=None)
        self.assertEqual(privada.public_key(), self.leer(servidor).public_key())
        self.assertNotEqual(privada.public_key(), self.leer(raiz).public_key())

    def test_la_autoridad_solo_vale_para_esta_pc_y_redes_locales(self):
        limites = self.leer(self.autoridad).extensions.get_extension_for_class(
            x509.NameConstraints,
        ).value
        permitidos = [str(n.value) for n in limites.permitted_subtrees]
        self.assertIn("pc-estudio", permitidos)
        self.assertIn("192.168.0.0/16", permitidos)
        nombres = self.leer(certificado.rutas(self.carpeta)[1]).extensions.get_extension_for_class(
            x509.SubjectAlternativeName,
        ).value
        self.assertNotIn("8.8.8.8", str(nombres))

    def test_avisa_si_cambia_el_nombre_o_esta_por_vencer(self):
        self.assertEqual(certificado.revisar(self.carpeta, "PC-Estudio")["problema"], "")
        self.assertIn("cambió de nombre", certificado.revisar(self.carpeta, "OTRA")["problema"])
        despues = datetime.now(timezone.utc) + timedelta(days=365 * certificado.ANIOS - 30)
        self.assertIn(
            "por vencer", certificado.revisar(self.carpeta, "PC-Estudio", despues)["problema"],
        )

    def pedir(self, confiar):
        _, publico, clave = certificado.rutas(self.carpeta)
        servidor = servidores.cifrado(aplicacion, "127.0.0.1", 0, publico, clave)
        hilo = threading.Thread(target=servidor.serve, daemon=True)
        hilo.start()
        try:
            contexto = ssl.create_default_context()
            if confiar:
                contexto.load_verify_locations(str(self.autoridad))
            abridor = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=contexto),
            )
            puerto = servidor.bind_addr[1]
            with abridor.open(f"https://localhost:{puerto}/", timeout=10) as respuesta:
                return respuesta.read()
        finally:
            servidor.stop()
            hilo.join(timeout=10)

    def test_conexion_real_con_el_certificado_instalado(self):
        self.assertEqual(self.pedir(confiar=True), b"https")

    def test_sin_instalarlo_no_se_confia(self):
        with self.assertRaises(urllib.error.URLError) as problema:
            self.pedir(confiar=False)
        self.assertIsInstance(problema.exception.reason, ssl.SSLCertVerificationError)


class CookiesTests(SimpleTestCase):
    def cookie(self, **pedido):
        def vista(request):
            respuesta = HttpResponse()
            respuesta.set_cookie("sessionid", "x")
            return respuesta

        return CookiesCifradas(vista)(RequestFactory().get("/", **pedido)).cookies["sessionid"]

    def test_solo_marca_las_que_viajan_cifradas(self):
        self.assertTrue(self.cookie(secure=True)["secure"])
        self.assertFalse(self.cookie()["secure"])


class AbrirTests(SimpleTestCase):
    @override_settings(LEX_PUERTO=8350, LEX_PUERTO_LOCAL=8349, LEX_HTTPS=True)
    def test_con_https_entra_por_el_puerto_local(self):
        self.assertEqual(abrir._direcciones()[0], "http://127.0.0.1:8349/")

    @override_settings(
        LEX_INSTALADO=True, LEX_PUERTO=8350, LEX_PUERTO_LOCAL=8349, LEX_HTTPS=True,
    )
    def test_si_todavia_no_se_reinicio_usa_la_otra(self):
        viva = "http://127.0.0.1:8350/"
        with mock.patch.object(abrir, "responde", lambda d: d == viva):
            with mock.patch.object(abrir, "_encender") as encender:
                salida = io.StringIO()
                call_command("abrir", sin_navegador=True, stdout=salida)
        encender.assert_not_called()
        self.assertIn(viva, salida.getvalue())


class PantallaHttpsTests(ConCarpeta, TestCase):
    def setUp(self):
        super().setUp()
        self.carpeta.mkdir(parents=True)
        (self.carpeta / instalacion.ARCHIVO).write_text("LEX_RED=1\n", encoding="utf-8")
        ajustes = override_settings(
            LEX_INSTALADO=True, LEX_DATOS=self.carpeta, LEX_HTTPS=False,
            LEX_BACKUP_DIR=self.carpeta / "backups",
        )
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.admin = Usuario.objects.create_superuser("admin1", password="x")
        self.client.force_login(self.admin)

    def mandar(self, orden, **extra):
        return self.client.post(reverse("cambiar_https"), {"orden": orden}, **extra)

    def guardado(self):
        return instalacion.leer(self.carpeta).get("LEX_HTTPS")

    def test_activar_crea_el_certificado_y_pide_reiniciar(self):
        self.assertContains(self.client.get(reverse("esta_pc")), "Desactivada")
        self.assertEqual(self.client.get(reverse("bajar_certificado")).status_code, 404)
        self.mandar("activar")
        self.assertEqual(self.guardado(), "1")
        pagina = self.client.get(reverse("esta_pc"))
        self.assertContains(pagina, "cambio sin aplicar")
        self.assertContains(pagina, "huella")
        bajada = self.client.get(reverse("bajar_certificado"))
        self.assertIn(b"BEGIN CERTIFICATE", b"".join(bajada.streaming_content))
        self.assertTrue(Cambio.objects.filter(descripcion__contains="cifrada activada").exists())

    def test_desactivar_conserva_el_certificado(self):
        self.mandar("activar")
        self.mandar("desactivar")
        self.assertEqual(self.guardado(), "0")
        self.assertTrue(certificado.existe(self.carpeta))

    def test_solo_desde_esta_pc_y_quien_administra(self):
        self.assertEqual(self.mandar("activar", REMOTE_ADDR="192.168.0.9").status_code, 403)
        self.client.force_login(Usuario.objects.create_user("abogada", password="x", rol="abogado"))
        self.assertEqual(self.mandar("activar").status_code, 403)
        self.assertIsNone(self.guardado())

    def test_el_comando_hace_lo_mismo(self):
        call_command("https", "activar", stdout=io.StringIO())
        self.assertEqual(self.guardado(), "1")
        call_command("https", "desactivar", stdout=io.StringIO())
        self.assertEqual(self.guardado(), "0")
