import shutil
import tempfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from usuarios.models import Usuario

from .models import Documento, Expediente


class DocumentoTests(TestCase):
    def setUp(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        ajustes = override_settings(MEDIA_ROOT=carpeta)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.expediente = Expediente.objects.create(caratula="Cobro de pesos", fuero="civil")

    def usuario(self, rol):
        return Usuario.objects.create_user(rol or "sinrol", password="x", rol=rol, is_staff=True)

    def documento(self):
        return Documento.objects.create(
            expediente=self.expediente, titulo="Demanda",
            archivo=SimpleUploadedFile("Demanda Pérez.pdf", b"contenido"),
        )

    def test_guarda_el_nombre_original_y_usa_uno_aleatorio_en_disco(self):
        documento = self.documento()
        self.assertEqual(documento.nombre_original, "Demanda Pérez.pdf")
        self.assertNotIn("Demanda", documento.archivo.name)

    def test_rechaza_extensiones_no_permitidas(self):
        documento = Documento(
            expediente=self.expediente, titulo="x", archivo=SimpleUploadedFile("virus.exe", b"x"),
        )
        with self.assertRaises(ValidationError):
            documento.full_clean()

    @override_settings(LEX_MAX_ADJUNTO_MB=0)
    def test_rechaza_archivos_demasiado_grandes(self):
        documento = Documento(
            expediente=self.expediente, titulo="x", archivo=SimpleUploadedFile("a.pdf", b"x"),
        )
        with self.assertRaises(ValidationError):
            documento.full_clean()

    def test_descarga_segun_permisos(self):
        url = reverse("descargar_documento", args=[self.documento().pk])
        self.assertEqual(self.client.get(url).status_code, 302)  # sin sesión: al login
        self.client.force_login(self.usuario(""))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.usuario("procurador"))
        respuesta = self.client.get(url)
        self.assertEqual(b"".join(respuesta.streaming_content), b"contenido")
        self.assertIn("attachment", respuesta["Content-Disposition"])

    def test_al_borrar_el_documento_se_borra_el_archivo(self):
        documento = self.documento()
        almacen, nombre = documento.archivo.storage, documento.archivo.name
        with self.captureOnCommitCallbacks(execute=True):
            documento.delete()
        self.assertFalse(almacen.exists(nombre))
