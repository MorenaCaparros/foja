import io
import os
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from auditoria.models import Cambio
from config import instalacion
from usuarios.models import Usuario

from . import servicio

CLAVE_DE_PRUEBA = "Tilo-y-menta-2026"


class ConCarpeta:
    """Cada prueba usa una carpeta de datos propia y no toca las variables de la PC."""

    def setUp(self):
        super().setUp()
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name) / "datos"
        entorno = mock.patch.dict(os.environ)
        entorno.start()
        self.addCleanup(entorno.stop)
        for nombre in [n for n in os.environ if n.startswith("LEX_")]:
            del os.environ[nombre]


class AjustesTests(ConCarpeta, SimpleTestCase):
    def activar(self):
        os.environ["LEX_DATOS"] = str(self.carpeta)
        return instalacion.activar(self.carpeta)

    def test_una_copia_de_desarrollo_no_es_instalacion(self):
        with tempfile.TemporaryDirectory() as programa:
            self.assertIsNone(instalacion.activar(Path(programa)))

    def test_la_marca_usa_la_carpeta_del_usuario(self):
        with tempfile.TemporaryDirectory() as programa:
            (Path(programa) / instalacion.MARCA).touch()
            os.environ["LOCALAPPDATA"] = str(self.carpeta)
            self.assertEqual(
                instalacion.carpeta_datos(Path(programa)), self.carpeta / "EstudioJuridico",
            )

    def test_crea_las_claves_y_las_pasa_al_entorno(self):
        self.activar()
        valores = instalacion.leer(self.carpeta)
        self.assertGreaterEqual(len(valores["LEX_SECRET_KEY"]), 50)
        self.assertRegex(valores["LEX_BACKUP_CLAVE"], r"^([a-z2-9]{5}-){4}[a-z2-9]{5}$")
        self.assertEqual(os.environ["LEX_BACKUP_CLAVE"], valores["LEX_BACKUP_CLAVE"])
        self.assertEqual(valores["LEX_RED"], "0")

    def test_no_pisa_las_claves_al_actualizar(self):
        self.activar()
        antes = instalacion.leer(self.carpeta)
        self.activar()
        self.assertEqual(instalacion.leer(self.carpeta), antes)

    def test_guardar_cambia_un_ajuste_y_deja_los_demas(self):
        self.activar()
        antes = instalacion.leer(self.carpeta)
        instalacion.guardar(self.carpeta, "LEX_RED", "1")
        instalacion.guardar(self.carpeta, "LEX_BACKUP_COPIA", r"E:\Copias del estudio")
        despues = instalacion.leer(self.carpeta)
        self.assertEqual(despues["LEX_RED"], "1")
        self.assertEqual(despues["LEX_BACKUP_COPIA"], r"E:\Copias del estudio")
        self.assertEqual(despues["LEX_SECRET_KEY"], antes["LEX_SECRET_KEY"])

    def test_no_permite_colar_otro_renglon(self):
        self.activar()
        for clave, valor in [("LEX_RED", "1\nLEX_SECRET_KEY=x"), ("PATH", "x")]:
            with self.assertRaises(ValueError):
                instalacion.guardar(self.carpeta, clave, valor)

    def test_acepta_la_marca_del_bloc_de_notas(self):
        self.activar()
        archivo = self.carpeta / instalacion.ARCHIVO
        archivo.write_text("LEX_RED=1\r\n", encoding="utf-8-sig")
        self.assertEqual(instalacion.leer(self.carpeta), {"LEX_RED": "1"})

    def test_acepta_entrar_por_el_nombre_de_la_pc(self):
        with mock.patch.object(instalacion, "direcciones", return_value=("PC-1", ["192.168.0.5"])):
            self.assertEqual(
                instalacion.anfitriones(),
                ["localhost", "127.0.0.1", "PC-1", "PC-1.local", "192.168.0.5"],
            )


class BaseInstalada(ConCarpeta, TestCase):
    def setUp(self):
        super().setUp()
        os.environ["LEX_DATOS"] = str(self.carpeta)
        instalacion.activar(self.carpeta)
        ajustes = override_settings(
            LEX_INSTALADO=True, LEX_DATOS=self.carpeta, LEX_RED=True,
            LEX_BACKUP_DIR=self.carpeta / "backups", LEX_BACKUP_COPIA="",
            LEX_BACKUP_CLAVE="clave-inventada", MEDIA_ROOT=self.carpeta / "media",
        )
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def administrar(self):
        usuario = Usuario.objects.create_superuser("duena", password=CLAVE_DE_PRUEBA)
        self.client.force_login(usuario)
        return usuario

    def anotar(self, texto, hace=timedelta()):
        carpeta = settings.LEX_BACKUP_DIR
        carpeta.mkdir(parents=True, exist_ok=True)
        cuando = timezone.localtime() - hace
        with open(carpeta / "registro.log", "a", encoding="utf-8") as registro:
            registro.write(f"{cuando:%Y-%m-%d %H:%M:%S} {texto}\n")


class PrimerIngresoTests(BaseInstalada):
    DATOS = {
        "first_name": "Ana", "last_name": "", "username": "ana",
        "password1": CLAVE_DE_PRUEBA, "password2": CLAVE_DE_PRUEBA,
    }

    def test_sin_usuarios_ingresar_lleva_a_crear_el_primero(self):
        self.assertRedirects(self.client.get(reverse("login")), reverse("primer_ingreso"))

    def test_crea_quien_administra_y_muestra_la_clave_de_backups(self):
        respuesta = self.client.post(reverse("primer_ingreso"), self.DATOS, follow=True)
        usuario = Usuario.objects.get()
        self.assertTrue(usuario.is_superuser and usuario.is_staff)
        self.assertTrue(usuario.check_password(CLAVE_DE_PRUEBA))
        self.assertRedirects(respuesta, reverse("esta_pc"))
        self.assertContains(respuesta, "clave-inventada")

    def test_desde_otra_computadora_no_se_puede(self):
        otra = {"REMOTE_ADDR": "192.168.0.20"}
        respuesta = self.client.get(reverse("login"), **otra)
        self.assertContains(respuesta, "Todavía falta un paso")
        self.assertEqual(
            self.client.post(reverse("primer_ingreso"), self.DATOS, **otra).status_code, 404,
        )
        self.assertFalse(Usuario.objects.exists())

    def test_con_un_usuario_creado_ya_no_existe(self):
        Usuario.objects.create_user("ana", password=CLAVE_DE_PRUEBA)
        self.assertEqual(self.client.post(reverse("primer_ingreso"), self.DATOS).status_code, 404)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    @override_settings(LEX_INSTALADO=False)
    def test_en_desarrollo_o_demo_no_existe(self):
        self.assertEqual(self.client.get(reverse("primer_ingreso")).status_code, 404)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)


class EstaPcTests(BaseInstalada):
    def test_solo_quien_administra(self):
        usuario = Usuario.objects.create_user(
            "abogada", password=CLAVE_DE_PRUEBA, rol=Usuario.Rol.ABOGADO,
        )
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("esta_pc")).status_code, 403)
        self.assertEqual(self.client.post(reverse("backup_ahora")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inicio")), reverse("esta_pc"))

    def test_la_clave_no_se_muestra_por_la_red(self):
        self.administrar()
        respuesta = self.client.get(reverse("esta_pc"), REMOTE_ADDR="192.168.0.20")
        self.assertEqual(respuesta.status_code, 403)

    def test_sin_sesion_pide_ingresar(self):
        Usuario.objects.create_user("ana", password=CLAVE_DE_PRUEBA)
        respuesta = self.client.get(reverse("esta_pc"))
        self.assertEqual(respuesta.status_code, 302)

    @override_settings(LEX_INSTALADO=False)
    def test_en_desarrollo_no_existe(self):
        self.administrar()
        self.assertEqual(self.client.get(reverse("esta_pc")).status_code, 404)

    def test_guarda_la_segunda_carpeta(self):
        self.administrar()
        with tempfile.TemporaryDirectory() as copia:
            self.client.post(reverse("esta_pc"), {"carpeta": f'"{copia}"'})
            self.assertEqual(settings.LEX_BACKUP_COPIA, str(Path(copia)))
            self.assertEqual(
                instalacion.leer(self.carpeta)["LEX_BACKUP_COPIA"], str(Path(copia)),
            )

    def test_rechaza_carpetas_que_no_sirven(self):
        self.administrar()
        for carpeta in ["relativa", str(self.carpeta / "no-existe"), str(self.carpeta)]:
            respuesta = self.client.post(reverse("esta_pc"), {"carpeta": carpeta})
            self.assertEqual(respuesta.status_code, 200, carpeta)
            self.assertTrue(respuesta.context["form"].errors, carpeta)
        self.assertNotIn("LEX_BACKUP_COPIA", instalacion.leer(self.carpeta))

    def test_backup_a_pedido(self):
        self.administrar()
        with mock.patch("instalacion.views.call_command") as comando:
            self.client.post(reverse("backup_ahora"))
        comando.assert_called_once_with("backup")

    def test_exportar_baja_el_zip_y_queda_anotado(self):
        self.administrar()
        respuesta = self.client.post(reverse("exportar_todo"))
        contenido = io.BytesIO(b"".join(respuesta.streaming_content))
        self.assertIn("attachment", respuesta["Content-Disposition"])
        with zipfile.ZipFile(contenido) as zf:
            self.assertIn("planillas/causas.csv", zf.namelist())
        self.assertEqual(Cambio.objects.get().accion, "exportacion")

    def test_exportar_solo_quien_administra_y_en_esta_pc(self):
        self.administrar()
        url = reverse("exportar_todo")
        self.assertEqual(self.client.post(url, REMOTE_ADDR="192.168.0.20").status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(Usuario.objects.create_user(
            "abogada", password=CLAVE_DE_PRUEBA, rol=Usuario.Rol.ABOGADO,
        ))
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertFalse(Cambio.objects.exists())

    def test_pedir_un_backup_exige_post(self):
        self.administrar()
        self.assertEqual(self.client.get(reverse("backup_ahora")).status_code, 405)


class AvisoDeBackupTests(BaseInstalada):
    def test_nunca_se_hizo(self):
        self.assertIn("ningún backup", servicio.problema_de_backup())

    def test_al_dia(self):
        self.anotar("OK: backup-x.zip")
        self.assertIsNone(servicio.problema_de_backup())

    def test_viejo(self):
        self.anotar("OK: backup-x.zip", hace=timedelta(days=3))
        self.assertIn("es del", servicio.problema_de_backup())

    def test_fallo_aunque_el_error_ocupe_varias_lineas(self):
        self.anotar("OK: backup-x.zip")
        self.anotar("ERROR: no se encuentra la carpeta\nsegundo renglón")
        self.assertIn("no se encuentra la carpeta", servicio.problema_de_backup())

    def test_se_ve_en_el_inicio(self):
        self.administrar()
        self.assertContains(self.client.get(reverse("inicio")), "ningún backup")


class BackupDiarioTests(BaseInstalada):
    def test_lo_hace_una_vez_por_dia(self):
        def crear(*args):
            settings.LEX_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            (settings.LEX_BACKUP_DIR / f"backup-{timezone.now().astimezone():%Y%m%d}-1.zip").touch()

        with mock.patch.object(servicio, "call_command", side_effect=crear) as comando:
            with mock.patch.object(servicio.connections, "close_all"):
                servicio.revisar_backup()
                servicio.revisar_backup()
        comando.assert_called_once_with("backup")

    def test_un_error_no_apaga_el_servidor(self):
        with mock.patch.object(servicio, "call_command", side_effect=RuntimeError("disco lleno")):
            with mock.patch.object(servicio.connections, "close_all"):
                with self.assertLogs("instalacion", level="ERROR"):
                    servicio.revisar_backup()


class CandadoTests(ConCarpeta, SimpleTestCase):
    def test_un_solo_servidor_a_la_vez(self):
        primero = servicio.Candado(self.carpeta / "servidor.lock")
        segundo = servicio.Candado(self.carpeta / "servidor.lock")
        self.assertTrue(primero.tomar())
        self.assertFalse(segundo.tomar())
        primero.soltar()
        self.assertTrue(segundo.tomar())
        segundo.soltar()
