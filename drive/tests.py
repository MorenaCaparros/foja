import json
import shutil
import tempfile
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from agenda.google import cifrado
from agenda.google.cliente import ErrorGoogle
from estudios import actual
from estudios.models import Estudio
from expedientes.models import Documento, Expediente
from personas.models import ArchivoPersona, Persona
from usuarios.models import Usuario

from . import servicio
from .almacen import Almacen
from .cliente import Drive
from .models import CarpetaDrive, ConexionDrive

TEMPORAL = tempfile.mkdtemp()
EN_DRIVE = {
    "LEX_ARCHIVOS_EN_DRIVE": True,
    "STORAGES": {
        **settings.STORAGES,
        "default": {"BACKEND": "drive.almacen.Almacen", "OPTIONS": {"location": TEMPORAL}},
    },
}


class DriveFalso:
    """Un Google Drive en memoria."""

    def __init__(self, limite=None):
        self.archivos, self.limite, self.siguiente = {}, limite, 0

    def _nuevo(self, **datos):
        self.siguiente += 1
        archivo_id = f"id{self.siguiente}"
        self.archivos[archivo_id] = {"trashed": False, **datos}
        return archivo_id

    def crear_carpeta(self, nombre, padre=None):
        return self._nuevo(name=nombre, padre=padre, carpeta=True)

    def renombrar(self, archivo_id, nombre):
        self.archivos[archivo_id]["name"] = nombre

    def subir(self, nombre, contenido, tipo, padre):
        if padre not in self.archivos:
            raise ErrorGoogle("no está", 404)
        return self._nuevo(name=nombre, padre=padre, contenido=contenido, tipo=tipo)

    def bajar(self, archivo_id):
        if archivo_id not in self.archivos:
            raise ErrorGoogle("no está", 404)
        return self.archivos[archivo_id]["contenido"]

    def a_la_papelera(self, archivo_id):
        self.archivos[archivo_id]["trashed"] = True

    def cuota(self):
        return 1000, self.limite, "estudio@gmail.test"

    def camino(self, archivo_id):
        partes = []
        while archivo_id:
            partes.insert(0, self.archivos[archivo_id]["name"])
            archivo_id = self.archivos[archivo_id].get("padre")
        return "/".join(partes)


@override_settings(**EN_DRIVE)
class ArchivosEnDriveTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMPORAL, ignore_errors=True)

    def setUp(self):
        self.drive = DriveFalso()
        parche = mock.patch.object(servicio, "_cliente", return_value=self.drive)
        parche.start()
        self.addCleanup(parche.stop)
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.abogada)
        self.causa = Expediente.objects.create(caratula="Pérez c/ Gómez s/ Daños", numero="12/2026", fuero="civil")

    def conectar(self, **extra):
        return ConexionDrive.objects.create(token_cifrado=cifrado.cifrar("token"), **extra)

    def subir(self, *archivos):
        return self.client.post(reverse("documento_subir", args=[self.causa.pk]), {
            "fecha": "2026-12-02", "archivos": list(archivos),
        })

    def test_sin_drive_conectado_no_se_sube_nada(self):
        respuesta = self.subir(SimpleUploadedFile("demanda.pdf", b"%PDF"))
        self.assertContains(respuesta, "conectar el Google Drive")
        self.assertFalse(Documento.objects.exists())

    def test_va_a_la_carpeta_de_la_causa(self):
        self.conectar()
        self.assertEqual(self.subir(SimpleUploadedFile("demanda.pdf", b"%PDF-1")).status_code, 302)
        documento = Documento.objects.get()
        self.assertTrue(documento.archivo.name.startswith("drive/"))
        archivo_id = documento.archivo.name.split("/")[1]
        camino = self.drive.camino(archivo_id)
        self.assertTrue(camino.startswith(f"Foja – {actual_estudio().nombre}/Causas/12-2026 – Pérez c/ Gómez"))
        self.assertTrue(camino.endswith("/demanda.pdf"))
        # Se baja desde Drive.
        respuesta = self.client.get(reverse("descargar_documento", args=[documento.pk]))
        self.assertEqual(b"".join(respuesta.streaming_content), b"%PDF-1")
        # El segundo archivo usa la misma carpeta.
        self.subir(SimpleUploadedFile("pericia.pdf", b"%PDF-2"))
        self.assertEqual(CarpetaDrive.objects.count(), 1)

    def test_al_borrar_va_a_la_papelera_del_drive(self):
        self.conectar()
        self.subir(SimpleUploadedFile("demanda.pdf", b"%PDF"))
        documento = Documento.objects.get()
        archivo_id = documento.archivo.name.split("/")[1]
        with self.captureOnCommitCallbacks(execute=True):
            documento.delete()
        self.assertTrue(self.drive.archivos[archivo_id]["trashed"])

    def test_si_cambia_la_caratula_se_renombra_la_carpeta(self):
        self.conectar()
        self.subir(SimpleUploadedFile("uno.pdf", b"1"))
        Expediente.objects.filter(pk=self.causa.pk).update(caratula="Pérez c/ Gómez s/ Cobro")
        self.subir(SimpleUploadedFile("dos.pdf", b"2"))
        carpeta = CarpetaDrive.objects.get()
        self.assertIn("Cobro", self.drive.archivos[carpeta.drive_id]["name"])

    def test_si_borraron_la_carpeta_en_drive_se_arma_de_nuevo(self):
        self.conectar()
        self.subir(SimpleUploadedFile("uno.pdf", b"1"))
        self.drive.archivos.clear()
        self.assertEqual(self.subir(SimpleUploadedFile("dos.pdf", b"2")).status_code, 302)
        self.assertEqual(Documento.objects.count(), 2)

    def test_sin_espacio_avisa_y_no_guarda(self):
        self.conectar(usado=95, limite=100)
        respuesta = self.subir(SimpleUploadedFile("grande.pdf", b"x" * 50))
        self.assertContains(respuesta, "No hay espacio suficiente")
        self.assertFalse(Documento.objects.exists())

    def test_archivo_borrado_en_drive_no_rompe(self):
        self.conectar()
        self.subir(SimpleUploadedFile("demanda.pdf", b"%PDF"))
        self.drive.archivos.clear()
        documento = Documento.objects.get()
        respuesta = self.client.get(reverse("descargar_documento", args=[documento.pk]))
        self.assertRedirects(respuesta, reverse("ficha", args=[self.causa.pk]), fetch_redirect_response=False)

    def test_archivos_de_clientes(self):
        self.conectar()
        persona = Persona.objects.create(apellido="Pérez", nombre="Ana")
        respuesta = self.client.post(reverse("persona_archivo_subir", args=[persona.pk]), {
            "archivo": SimpleUploadedFile("dni.pdf", b"%PDF"),
        })
        self.assertEqual(respuesta.status_code, 302)
        archivo = ArchivoPersona.objects.get()
        self.assertEqual(archivo.titulo, "dni")
        camino = self.drive.camino(archivo.archivo.name.split("/")[1])
        self.assertTrue(camino.endswith("/Clientes/Pérez, Ana/dni.pdf"), camino)
        self.assertContains(self.client.get(reverse("persona", args=[persona.pk])), "dni")
        respuesta = self.client.get(reverse("persona_archivo", args=[archivo.pk]))
        self.assertEqual(b"".join(respuesta.streaming_content), b"%PDF")

    def test_no_guarda_en_el_drive_de_otro_estudio(self):
        self.conectar()
        otro = Estudio.objects.create(nombre="Otro")
        with self.assertRaises(ValueError):
            Almacen(location=TEMPORAL).save(f"documentos/e{otro.pk}/{self.causa.pk}/x.pdf", SimpleUploadedFile("x.pdf", b"1"))


def actual_estudio():
    return Estudio.objects.get(pk=actual.actual_id())


class CuotaTests(SimpleTestCase):
    def test_avisos_al_80_90_y_95(self):
        for usado, aviso in ((10, None), (80, 80), (91, 90), (99, 95)):
            with self.subTest(usado=usado):
                self.assertEqual(ConexionDrive(usado=usado, limite=100).aviso, aviso)
        self.assertIsNone(ConexionDrive(usado=10, limite=None).aviso)


class ClienteTests(SimpleTestCase):
    def test_subida_reanudable_y_cuota(self):
        pedidos = []

        def transporte(metodo, url, cabeceras, cuerpo):
            pedidos.append((metodo, url, cabeceras, cuerpo))
            if url.startswith("https://oauth2"):
                return 200, {}, json.dumps({"access_token": "a"}).encode()
            if metodo == "POST" and "uploadType=resumable" in url:
                return 200, {"Location": "https://www.googleapis.com/upload/drive/v3/files?upload_id=1"}, b""
            if metodo == "PUT":
                return 200, {}, b'{"id": "nuevo"}'
            return 200, {}, json.dumps({"storageQuota": {"limit": "100", "usage": "40"},
                                        "user": {"emailAddress": "e@gmail.test"}}).encode()

        drive = Drive("refresco", transporte)
        self.assertEqual(drive.subir("a.pdf", b"123", "application/pdf", "carpeta"), "nuevo")
        inicio = next(p for p in pedidos if "uploadType=resumable" in p[1])
        self.assertEqual(json.loads(inicio[3]), {"name": "a.pdf", "parents": ["carpeta"]})
        self.assertEqual(inicio[2]["X-Upload-Content-Length"], "3")
        self.assertEqual(drive.cuota(), (40, 100, "e@gmail.test"))

    def test_drive_lleno(self):
        def transporte(metodo, url, cabeceras, cuerpo):
            if url.startswith("https://oauth2"):
                return 200, {}, b'{"access_token": "a"}'
            error = {"error": {"message": "lleno", "errors": [{"reason": "storageQuotaExceeded"}]}}
            return 403, {}, json.dumps(error).encode()

        with self.assertRaises(ErrorGoogle) as contexto:
            Drive("r", transporte).subir("a.pdf", b"1", "application/pdf", "c")
        self.assertEqual(contexto.exception.codigo, "storageQuotaExceeded")
        self.assertIn("lleno", str(servicio._traducir(contexto.exception).messages[0]))


@override_settings(LEX_GOOGLE_CLIENT_ID="cliente", LEX_GOOGLE_CLIENT_SECRET="s", **EN_DRIVE)
class ConectarTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user("socia", password="x", rol="admin")
        self.client.force_login(self.admin)

    def test_solo_admins(self):
        self.client.force_login(Usuario.objects.create_user("abogado", password="x", rol="abogado"))
        self.assertEqual(self.client.get(reverse("drive")).status_code, 403)
        self.assertEqual(self.client.post(reverse("drive_conectar")).status_code, 403)

    def test_conectar_vuelve_por_la_direccion_del_calendario(self):
        respuesta = self.client.post(reverse("drive_conectar"))
        self.assertIn("drive.file", respuesta["Location"])
        estado = self.client.session["drive_oauth"][0]
        with mock.patch("agenda.google.cliente.canjear_codigo", return_value="refresco") as canje, \
                mock.patch.object(servicio, "_cliente", return_value=DriveFalso(limite=10_000)):
            respuesta = self.client.get(reverse("google_volver"), {"state": estado, "code": "c"})
        self.assertRedirects(respuesta, reverse("drive"), fetch_redirect_response=False)
        self.assertIn("drive.file", canje.call_args.kwargs["alcance"])
        con = ConexionDrive.objects.get()
        self.assertEqual((con.cuenta, con.limite), ("estudio@gmail.test", 10_000))
        self.assertEqual(cifrado.descifrar(con.token_cifrado), "refresco")
        self.assertContains(self.client.get(reverse("drive")), "estudio@gmail.test")

    def test_si_cambia_de_estudio_mientras_autoriza_no_se_guarda_en_el_otro(self):
        from estudios.middleware import CLAVE_SESION
        from estudios.models import Membresia

        otro = Estudio.objects.create(nombre="Otro estudio")
        Membresia.objects.create(estudio=otro, usuario=self.admin, rol="admin")
        self.client.post(reverse("drive_conectar"))
        estado = self.client.session["drive_oauth"][0]
        sesion = self.client.session
        sesion[CLAVE_SESION] = otro.pk
        sesion.save()
        with mock.patch("agenda.google.cliente.canjear_codigo", return_value="refresco") as canje:
            self.client.get(reverse("google_volver"), {"state": estado, "code": "c"})
        canje.assert_not_called()
        self.assertFalse(ConexionDrive.todos.exclude(token_cifrado="").exists())

    def test_el_aviso_para_admins_cuando_falta_conectar(self):
        self.assertContains(self.client.get(reverse("inicio")), "conectá el Google Drive del estudio")


@override_settings(LEX_GOOGLE_CLIENT_ID="cliente", **EN_DRIVE)
class ArchivosDeEjemploTests(TestCase):
    def test_con_el_drive_conectado_se_suman(self):
        from collections import defaultdict

        from expedientes import datos_inventados

        admin = Usuario.objects.create_user("socia", password="x", rol="admin")
        datos_inventados.cargar(defaultdict(lambda: admin), con_archivos=False)
        self.client.force_login(admin)
        self.assertNotContains(self.client.get(reverse("drive")), "Sumar archivos de ejemplo")
        ConexionDrive.objects.create(token_cifrado=cifrado.cifrar("token"))
        drive = DriveFalso()
        with mock.patch.object(servicio, "_cliente", return_value=drive):
            self.assertContains(self.client.get(reverse("drive")), "Sumar archivos de ejemplo")
            self.client.post(reverse("drive_ejemplo"))
        self.assertEqual(Documento.objects.count(), 5)
        self.assertEqual(ArchivoPersona.objects.count(), 2)
        self.assertTrue(all(d.archivo.name.startswith("drive/") for d in Documento.objects.all()))
