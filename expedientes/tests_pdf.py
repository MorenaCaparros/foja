import io
import shutil
import tempfile

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from pypdf import PdfReader, PdfWriter

from usuarios.models import Usuario

from . import pdf
from .models import Documento, Expediente


def un_pdf(*anchos, clave=None):
    """Un PDF con una página en blanco por cada ancho, para reconocerlas después."""
    salida = PdfWriter()
    for ancho in anchos:
        salida.add_blank_page(width=ancho, height=100)
    if clave:
        salida.encrypt(clave, algorithm="RC4-128")
    buffer = io.BytesIO()
    salida.write(buffer)
    return buffer.getvalue()


def anchos(contenido):
    return [int(p.mediabox.width) for p in PdfReader(io.BytesIO(contenido)).pages]


class PaginasTests(SimpleTestCase):
    def test_lee_tramos_en_el_orden_escrito(self):
        self.assertEqual(pdf.leer_paginas("3, 1-2", 5), [2, 0, 1])

    def test_rechaza_lo_que_no_existe(self):
        for texto in ("", "0", "6", "3-1", "a", "1-", "-2", "1-99999999"):
            with self.assertRaises(pdf.ProblemaConElPdf, msg=texto):
                pdf.leer_paginas(texto, 5)

    def test_limita_las_repeticiones(self):
        with self.assertRaises(pdf.ProblemaConElPdf):
            pdf.leer_paginas(",".join(["1-1000"] * 10), 1000)


class HerramientasTests(TestCase):
    def setUp(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        ajustes = override_settings(MEDIA_ROOT=carpeta)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.usuario = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.usuario)
        self.causa = Expediente.objects.create(caratula="Causa inventada", fuero="civil")
        self.uno = self.subir("Uno", un_pdf(101, 102))
        self.dos = self.subir("Dos", un_pdf(201))
        self.url = reverse("herramientas_pdf", args=[self.causa.pk])

    def subir(self, titulo, contenido, nombre="a.pdf", causa=None):
        return Documento.objects.create(
            expediente=causa or self.causa, titulo=titulo,
            archivo=ContentFile(contenido, name=nombre),
        )

    def unir(self, **extra):
        datos = {
            "accion": "unir", "destino": "descarga", "titulo": "Unidos",
            f"orden-{self.dos.pk}": "1", f"orden-{self.uno.pk}": "2", **extra,
        }
        return self.client.post(self.url, datos)

    def test_une_en_el_orden_pedido(self):
        respuesta = self.unir()
        self.assertEqual(respuesta["Content-Disposition"], 'attachment; filename="unidos.pdf"')
        self.assertEqual(anchos(respuesta.content), [201, 101, 102])
        self.assertEqual(Documento.objects.count(), 2)

    def test_guarda_en_la_causa_sin_tocar_los_originales(self):
        self.assertRedirects(self.unir(destino="causa"), reverse("ficha", args=[self.causa.pk]))
        nuevo = Documento.objects.get(titulo="Unidos")
        self.assertEqual(nuevo.subido_por, self.usuario)
        with nuevo.archivo.open("rb") as archivo:
            self.assertEqual(anchos(archivo.read()), [201, 101, 102])
        with self.uno.archivo.open("rb") as archivo:
            self.assertEqual(anchos(archivo.read()), [101, 102])

    def test_saca_paginas(self):
        respuesta = self.client.post(self.url, {
            "accion": "paginas", "destino": "descarga", "titulo": "Una",
            "documento": self.uno.pk, "paginas": "2",
        })
        self.assertEqual(anchos(respuesta.content), [102])

    def test_explica_los_problemas(self):
        self.assertContains(self.unir(**{f"orden-{self.uno.pk}": ""}), "al menos dos")
        roto = self.subir("Roto", b"esto no es un pdf")
        self.assertContains(self.unir(**{f"orden-{roto.pk}": "3"}), "puede estar dañado")
        cerrado = self.subir("Cerrado", un_pdf(1, clave="secreta"))
        self.assertContains(self.unir(**{f"orden-{cerrado.pk}": "3"}), "protegido con clave")

    def test_no_acepta_archivos_de_otra_causa(self):
        otra = Expediente.objects.create(caratula="Otra", fuero="civil")
        ajeno = self.subir("Ajeno", un_pdf(5), causa=otra)
        respuesta = self.client.post(self.url, {
            "accion": "paginas", "destino": "descarga", "titulo": "x",
            "documento": ajeno.pk, "paginas": "1",
        })
        self.assertContains(respuesta, "Elegí un archivo")

    def test_solo_muestra_pdf(self):
        self.subir("Foto", b"x", nombre="foto.jpg")
        self.assertNotContains(self.client.get(self.url), "Foto")

    def test_pide_ingresar(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
