import re
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from agenda import avisos
from caducidad import calculo
from caducidad.models import Control
from consultas.conflictos import revisar
from consultas.models import Consulta
from honorarios.views import resumir
from honorarios.models import Honorario
from modelos import relleno
from modelos.models import Modelo
from personas.models import Persona
from usuarios.models import Usuario

from .models import Documento, Escrito, Expediente

CLAVE = "clave-larga-de-prueba"


def cargar(**opciones):
    call_command("datos_demo", stdout=StringIO(), **opciones)


class DemoTests(TestCase):
    @override_settings(LEX_DEMO=False, LEX_DEMO_CLAVE=CLAVE)
    def test_no_corre_fuera_de_la_demo(self):
        with self.assertRaises(CommandError):
            cargar()
        self.assertFalse(Usuario.objects.exists())

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE="corta")
    def test_exige_una_clave_larga(self):
        with self.assertRaises(CommandError):
            cargar()
        self.assertFalse(Usuario.objects.exists())

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE)
    def test_se_puede_repetir_sin_duplicar_ni_pisar_cambios(self):
        cargar()
        cantidades = (Expediente.objects.count(), Persona.objects.count(), Usuario.objects.count())
        Escrito.objects.filter(titulo="Impugna pericia").update(titulo="Modificado")
        cargar()
        self.assertEqual(
            (Expediente.objects.count(), Persona.objects.count(), Usuario.objects.count()),
            cantidades,
        )
        self.assertTrue(Escrito.objects.filter(titulo="Modificado").exists())
        self.assertTrue(self.client.login(username="abogada", password=CLAVE))
        self.assertFalse(Usuario.objects.filter(is_superuser=True).exists())
        self.assertFalse(Documento.objects.exists())

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE, LEX_DEMO_VISITA_CLAVE="")
    def test_sin_clave_de_visita_no_hay_visita(self):
        cargar()
        self.assertFalse(Usuario.objects.filter(username="visita").exists())

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE, LEX_DEMO_VISITA_CLAVE="visita-publica-1")
    def test_visita_entra_con_su_clave_y_no_con_la_otra(self):
        cargar()
        self.assertTrue(self.client.login(username="visita", password="visita-publica-1"))
        self.assertEqual(self.client.get(reverse("ficha", args=[Expediente.objects.first().pk])).status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username="visita", password=CLAVE))
        self.assertFalse(self.client.login(username="abogada", password="visita-publica-1"))
        self.assertFalse(Usuario.objects.get(username="visita").is_superuser)

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE)
    def test_la_clave_de_visita_tiene_que_ser_larga_y_distinta(self):
        for clave in ("corta", CLAVE):
            with self.subTest(clave=clave), override_settings(LEX_DEMO_VISITA_CLAVE=clave):
                with self.assertRaises(CommandError):
                    cargar()
        self.assertFalse(Usuario.objects.exists())

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE)
    def test_sacar_la_clave_de_visita_la_desactiva(self):
        with override_settings(LEX_DEMO_VISITA_CLAVE="visita-publica-1"):
            cargar()
        with override_settings(LEX_DEMO_VISITA_CLAVE=""):
            cargar()
        self.assertFalse(self.client.login(username="visita", password="visita-publica-1"))
        self.assertTrue(self.client.login(username="abogada", password=CLAVE))

    @override_settings(LEX_DEMO=True, LEX_DEMO_CLAVE=CLAVE)
    def test_en_la_demo_no_se_suben_archivos_y_se_avisa(self):
        cargar()
        causa = Expediente.objects.first()
        self.client.force_login(Usuario.objects.get(username="abogada"))
        url = reverse("documento_subir", args=[causa.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        ficha = self.client.get(reverse("ficha", args=[causa.pk]))
        self.assertNotContains(ficha, url)
        self.assertContains(ficha, "DEMO de prueba")


class LocalTests(TestCase):
    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)
        ajustes = override_settings(
            DEBUG=True, LEX_DEMO=False, BASE_DIR=self.carpeta, MEDIA_ROOT=self.carpeta / "media",
        )
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def test_la_clave_queda_en_un_archivo_y_no_se_muestra(self):
        salida = StringIO()
        call_command("datos_demo", local=True, stdout=salida)
        acceso = (self.carpeta / "acceso-local.txt").read_text("utf-8")
        clave = re.search(r"Clave: (\S+)", acceso).group(1)
        self.assertNotIn(clave, salida.getvalue())
        self.assertTrue(self.client.login(username="abogada", password=clave))

    def test_no_mezcla_con_datos_existentes(self):
        Persona.objects.create(apellido="Real")
        with self.assertRaises(CommandError):
            cargar(local=True)
        self.assertEqual((Persona.objects.count(), Usuario.objects.count()), (1, 0))

    def test_no_pisa_la_clave_de_un_usuario_existente(self):
        Usuario.objects.create_user("abogada", password="la-suya")
        with self.assertRaises(CommandError):
            cargar(local=True)
        self.assertTrue(Usuario.objects.get().check_password("la-suya"))

    @override_settings(DEBUG=False)
    def test_solo_en_desarrollo(self):
        with self.assertRaises(CommandError):
            cargar(local=True)

    def test_los_datos_muestran_cada_situacion(self):
        cargar(local=True)
        estados = {c.resultado.estado for c in calculo.evaluar(Control.objects.all())}
        self.assertLessEqual(
            {"intimada", "expuesta", "pronto", "corriendo", "suspendido", "no_procede"}, estados,
        )
        vencidos, proximos = avisos.pendientes()
        self.assertTrue(vencidos and proximos)
        self.assertTrue(avisos.dormidas())
        saldos = [h.saldo for h in resumir(Honorario.objects.all())[0]]
        self.assertTrue(any(s > 0 for s in saldos) and any(s == 0 for s in saldos))
        self.assertEqual({c.estado for c in Consulta.objects.all()}, set(Consulta.Estado.values))
        self.assertTrue(any(revisar(c) for c in Consulta.objects.all()))
        self.assertEqual(
            {d.texto_estado for d in Documento.objects.all()}, {"ok", "sin_texto"},
        )

    def test_los_modelos_no_usan_datos_inexistentes_y_las_pantallas_cargan(self):
        cargar(local=True)
        abogada = Usuario.objects.get(username="abogada")
        causa = Expediente.objects.get(numero="DEMO-0001")
        for modelo in Modelo.objects.all():
            _, _, desconocidos = relleno.completar(
                modelo.contenido, relleno.datos_de(causa, abogada),
            )
            self.assertEqual(desconocidos, [], modelo.nombre)
        self.client.force_login(abogada)
        urls = [reverse(n) for n in (
            "inicio", "lista", "agenda", "caducidad", "consultas", "honorarios", "modelos",
            "personas", "reglas", "feriados", "valores",
        )]
        urls += [reverse("ficha", args=[c.pk]) for c in Expediente.objects.all()]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
