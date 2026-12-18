import io
import shutil
import tempfile
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from agenda.models import Evento
from personas.models import Persona
from usuarios.models import Usuario

from . import extraccion
from .busqueda_global import buscar, fragmento
from .models import Documento, Escrito, Expediente, Movimiento


def pdf(texto=""):
    """Un PDF mínimo de una página; sin texto simula un escaneo."""
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(width=300, height=300)
    if texto:
        fuente = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        pagina[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({
                NameObject("/F1"): escritor._add_object(fuente),
            }),
        })
        flujo = DecodedStreamObject()
        flujo.set_data(f"BT /F1 12 Tf 20 200 Td ({texto}) Tj ET".encode("latin-1"))
        pagina[NameObject("/Contents")] = escritor._add_object(flujo)
    salida = io.BytesIO()
    escritor.write(salida)
    return salida.getvalue()


def docx(xml):
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as comprimido:
        comprimido.writestr("word/document.xml", xml)
    return salida.getvalue()


class ExtraccionTests(TestCase):
    def leer(self, contenido, nombre):
        return extraccion.extraer(io.BytesIO(contenido), nombre)

    def test_pdf_con_texto_y_escaneado(self):
        self.assertEqual(self.leer(pdf("cedula de notificacion"), "a.pdf"),
                         ("cedula de notificacion", "ok"))
        self.assertEqual(self.leer(pdf(), "a.pdf"), ("", "sin_texto"))

    def test_word_junta_las_palabras_partidas_por_formato(self):
        xml = (
            '<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>Deman</w:t></w:r>'
            '<w:r><w:t>da</w:t></w:r></w:p><w:p><w:r><w:t>Señor Juez</w:t></w:r></w:p>'
            "</w:body></w:document>"
        )
        self.assertEqual(self.leer(docx(xml), "a.docx"), ("Demanda Señor Juez", "ok"))

    def test_texto_plano_en_codificacion_de_windows(self):
        self.assertEqual(self.leer("años".encode("cp1252"), "a.txt"), ("años", "ok"))

    def test_archivos_rotos_o_peligrosos_no_hacen_fallar(self):
        bomba = '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
        for contenido, nombre in [
            (b"no es un pdf", "a.pdf"), (b"no es un zip", "a.docx"), (docx(bomba), "a.docx"),
        ]:
            with self.subTest(nombre=nombre):
                self.assertEqual(self.leer(contenido, nombre), ("", "error"))
        self.assertEqual(self.leer(b"x", "a.jpg"), ("", "no_soportado"))


class Base(TestCase):
    def setUp(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        ajustes = override_settings(MEDIA_ROOT=carpeta)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.causa = Expediente.objects.create(caratula="Pérez c/ Gómez", fuero="civil")
        self.otra = Expediente.objects.create(caratula="Otra causa", fuero="civil")
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.abogada)

    def escrito(self, texto, causa=None, titulo="Escrito"):
        return Escrito.objects.create(
            expediente=causa or self.causa, titulo=titulo,
            contenido={"ops": [{"insert": texto + "\n"}]},
        )

    def documento(self, contenido, nombre="adjunto.pdf"):
        return Documento.objects.create(
            expediente=self.causa, titulo="Adjunto",
            archivo=SimpleUploadedFile(nombre, contenido),
        )

    def titulos(self, texto, usuario=None, **extra):
        grupos = buscar(texto, usuario or self.abogada, **extra)
        return {nombre: [h.titulo for h in filas] for nombre, filas, _ in grupos}


class BusquedaGlobalTests(Base):
    def test_encuentra_dentro_de_escritos_sin_importar_acentos(self):
        self.escrito("Solicito la EJECUCIÓN de la sentencia", titulo="Pedido")
        self.assertEqual(self.titulos("ejecucion sentencia"), {"Escritos": ["Pedido"]})
        self.assertEqual(self.titulos("ejecucion inexistente"), {})

    def test_encuentra_dentro_de_un_pdf_subido(self):
        self.documento(pdf("pericia contable"))
        self.assertEqual(self.titulos("pericia"), {"Archivos": ["Adjunto"]})

    def test_editar_un_escrito_actualiza_la_busqueda(self):
        escrito = self.escrito("texto viejo")
        datos = {
            "titulo": "Escrito", "fecha": "2026-11-28", "version": 1,
            "contenido": '{"ops": [{"insert": "contenido nuevo\\n"}]}', "html": "<p>x</p>",
        }
        self.client.post(reverse("escrito_guardar", args=[escrito.pk]), datos)
        self.assertIn("Escritos", self.titulos("nuevo"))
        self.assertEqual(self.titulos("viejo"), {})

    def test_lo_de_la_papelera_no_aparece(self):
        escrito = self.escrito("secreto borrado")
        self.client.post(reverse("escrito_borrar", args=[escrito.pk]))
        self.assertEqual(self.titulos("borrado"), {})

    def test_limitada_a_una_causa(self):
        self.escrito("embargo preventivo", titulo="Acá")
        self.escrito("embargo preventivo", causa=self.otra, titulo="Allá")
        self.assertEqual(self.titulos("embargo", causa=self.causa), {"Escritos": ["Acá"]})

    def test_busca_en_causas_personas_movimientos_y_agenda(self):
        Persona.objects.create(apellido="Quiroga")
        Movimiento.objects.create(expediente=self.causa, fecha="2026-01-01", descripcion="Quiroga contesta")
        Evento.objects.create(tipo="tarea", titulo="Llamar a Quiroga", fecha="2026-01-01",
                              responsable=self.abogada)
        self.assertEqual(set(self.titulos("quiroga")), {"Personas", "Movimientos", "Agenda"})
        self.assertIn("Causas", self.titulos("gomez"))

    def test_respeta_permisos(self):
        self.escrito("reservado")
        sin_rol = Usuario.objects.create_user("sinrol", password="x")
        self.assertEqual(self.titulos("reservado", sin_rol), {})
        self.client.force_login(sin_rol)
        self.assertNotContains(self.client.get(reverse("buscar"), {"q": "reservado"}), "Escrito")

    def test_el_recorte_marca_la_palabra_original_con_acento(self):
        antes, coincidencia, despues = fragmento("Pido la ejecución forzada", ["ejecucion"])
        self.assertEqual((antes, coincidencia, despues), ("Pido la ", "ejecución", " forzada"))
        self.assertEqual(fragmento("Straße larga", ["larga"])[1], "larga")
        self.assertEqual(fragmento("nada", ["zzz"]), ())

    def test_el_contenido_se_muestra_escapado(self):
        self.escrito("<script>alert(1)</script> embargo")
        respuesta = self.client.get(reverse("buscar"), {"q": "embargo"})
        self.assertNotContains(respuesta, "<script>alert(1)")
        self.assertContains(respuesta, "<mark>embargo</mark>")

    def test_pantalla_y_recuadro_rapido(self):
        for numero in range(7):
            self.escrito("repetido", titulo=f"E{numero}")
        url = reverse("buscar")
        completa = self.client.get(url, {"q": "repetido"})
        self.assertContains(completa, "<!doctype html>")
        rapida = self.client.get(url, {"q": "repetido"}, HTTP_HX_REQUEST="true")
        self.assertNotContains(rapida, "<!doctype html>")
        self.assertContains(rapida, "data-resultado", count=5)
        self.assertContains(rapida, "Ver todos")
        self.assertContains(self.client.get(url, {"q": "a"}), "al menos dos letras")
        self.assertEqual(self.client.get(url, {"q": "x", "causa": "999999"}).status_code, 404)

    def test_la_ficha_avisa_si_un_pdf_es_escaneado(self):
        self.documento(pdf())
        ficha = self.client.get(reverse("ficha", args=[self.causa.pk]))
        self.assertContains(ficha, "escaneado: no se puede buscar adentro")

    def test_el_comando_indexa_lo_pendiente(self):
        documento = self.documento(pdf("pericia"))
        Documento.objects.update(texto="", texto_estado="", busqueda="")
        call_command("indexar_documentos", stdout=io.StringIO())
        documento.refresh_from_db()
        self.assertEqual((documento.texto, documento.texto_estado), ("pericia", "ok"))
