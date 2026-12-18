import io
import json
import zipfile
from datetime import timedelta
from xml.etree import ElementTree

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from usuarios.models import Usuario

from .models import Escrito, Expediente, VersionEscrito
from .word import W, ArchivoInvalido, a_docx, desde_docx

COMPLETO = {"ops": [
    {"insert": "DEMANDA"}, {"insert": "\n", "attributes": {"header": 1, "align": "center"}},
    {"insert": "Señor Juez: "}, {"insert": "negrita", "attributes": {"bold": True}},
    {"insert": " y "}, {"insert": "todo", "attributes": {"italic": True, "underline": True}},
    {"insert": " <&> "}, {"insert": "enlace", "attributes": {"link": "https://example.com/?a=1&b=2"}},
    {"insert": "\n", "attributes": {"align": "justify", "indent": 1}},
    {"insert": "\tUno"}, {"insert": "\n", "attributes": {"list": "ordered"}},
    {"insert": "Dentro"}, {"insert": "\n", "attributes": {"list": "bullet", "indent": 1}},
    {"insert": "Dos"}, {"insert": "\n", "attributes": {"list": "ordered"}},
    {"insert": "\nCita textual"},{"insert": "\n", "attributes": {"blockquote": True}},
]}


def docx(cuerpo, extras=None):
    archivos = {
        "word/document.xml": f'<w:document xmlns:w="{W}"><w:body>{cuerpo}</w:body></w:document>',
        **(extras or {}),
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as comprimido:
        for nombre, contenido in archivos.items():
            comprimido.writestr(nombre, contenido)
    salida.seek(0)
    return salida


def texto(contenido):
    return "".join(op["insert"] for op in contenido["ops"])


class ConversionTests(SimpleTestCase):
    def test_ida_y_vuelta_conserva_texto_y_formato(self):
        contenido, avisos = desde_docx(io.BytesIO(a_docx(COMPLETO)))
        self.assertEqual(contenido, COMPLETO)
        self.assertEqual(avisos, [])

    def test_todas_las_partes_son_xml_valido(self):
        with zipfile.ZipFile(io.BytesIO(a_docx(COMPLETO))) as comprimido:
            for nombre in comprimido.namelist():
                ElementTree.fromstring(comprimido.read(nombre))

    def test_un_escrito_vacio_o_con_caracteres_raros_se_exporta(self):
        for contenido in ({}, {"ops": [{"insert": "a\x0bb\x00\n"}]}):
            ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(a_docx(contenido))).read("word/document.xml"))

    def test_trae_cambios_aceptados_y_avisa_lo_que_no_entra(self):
        cuerpo = (
            "<w:p><w:r><w:t>Queda </w:t></w:r><w:ins><w:r><w:t>agregado</w:t></w:r></w:ins>"
            "<w:del><w:r><w:delText>borrado</w:delText></w:r></w:del><w:r><w:drawing/></w:r></w:p>"
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        )
        membrete = f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>Estudio</w:t></w:r></w:p></w:hdr>'
        contenido, avisos = desde_docx(docx(cuerpo, {"word/header1.xml": membrete}))
        self.assertEqual(texto(contenido), "Queda agregado\nA | B\n")
        junto = " ".join(avisos)
        for esperado in ("imágenes", "tablas", "encabezados"):
            self.assertIn(esperado, junto)

    def test_toma_estilos_sangria_de_primera_linea_y_saltos(self):
        estilos = (
            f'<w:styles xmlns:w="{W}">'
            '<w:style w:type="paragraph" w:styleId="Ttulo2"><w:name w:val="heading 2"/>'
            "<w:rPr><w:b/></w:rPr></w:style>"
            '<w:style w:type="paragraph" w:styleId="Fuerte"><w:name w:val="Fuerte"/>'
            '<w:pPr><w:jc w:val="both"/></w:pPr><w:rPr><w:b/></w:rPr></w:style></w:styles>'
        )
        cuerpo = (
            '<w:p><w:pPr><w:pStyle w:val="Ttulo2"/></w:pPr><w:r><w:t>Hechos</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="Fuerte"/><w:ind w:firstLine="1418"/></w:pPr>'
            '<w:r><w:t>Uno</w:t><w:br/><w:t>Dos</w:t></w:r>'
            '<w:r><w:rPr><w:b w:val="0"/></w:rPr><w:t> tres</w:t></w:r></w:p>'
        )
        contenido, _ = desde_docx(docx(cuerpo, {"word/styles.xml": estilos}))
        negrita = {"bold": True}
        justificado = {"align": "justify", "sangria": "1"}
        self.assertEqual(contenido["ops"], [
            {"insert": "Hechos"}, {"insert": "\n", "attributes": {"header": 2}},
            {"insert": "Uno", "attributes": negrita},
            {"insert": "\n", "attributes": justificado},
            {"insert": "Dos", "attributes": negrita}, {"insert": " tres"},
            {"insert": "\n", "attributes": justificado},
        ])

    def test_rechaza_lo_que_no_es_un_word(self):
        malos = [
            io.BytesIO(b"no es un zip"), docx(""),
            io.BytesIO(b""),
            docx("<w:p/>", {"word/styles.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x/>'}),
        ]
        for malo in malos:
            with self.assertRaises(ArchivoInvalido):
                desde_docx(malo)


class VersionesTests(TestCase):
    def setUp(self):
        self.causa = Expediente.objects.create(caratula="Causa", fuero="civil")
        self.abogada = self.usuario("abogado")
        self.client.force_login(self.abogada)
        self.escrito = Escrito.objects.create(
            expediente=self.causa, titulo="Demanda", modificado_por=self.abogada,
        )

    def usuario(self, rol, nombre=None):
        return Usuario.objects.create_user(nombre or rol, rol=rol)

    def url(self, nombre, *extra):
        return reverse(nombre, args=[self.escrito.pk, *extra])

    def guardar(self, escrito_texto):
        self.escrito.refresh_from_db()
        contenido = {"ops": [{"insert": escrito_texto + "\n"}]}
        respuesta = self.client.post(self.url("escrito_guardar"), {
            "titulo": "Demanda", "fecha": "2026-11-28", "hora": "10:00",
            "version": self.escrito.version, "contenido": json.dumps(contenido),
            "html": f"<p>{escrito_texto}</p>",
        })
        self.assertEqual(respuesta.status_code, 200, respuesta.content)

    def guardadas(self):
        return [v.texto for v in self.escrito.versiones.order_by("pk")]

    def envejecer(self, minutos=11):
        antes = timezone.now() - timedelta(minutes=minutos)
        Escrito.objects.filter(pk=self.escrito.pk).update(modificado=antes)

    def test_no_guarda_una_version_por_cada_tecla(self):
        for texto_ in ("a", "ab", "abc", "abcd"):
            self.guardar(texto_)
        self.assertEqual(self.guardadas(), ["a"])  # la primera, y ninguna más enseguida

    def test_aparta_una_version_tras_una_pausa(self):
        self.guardar("uno")
        self.guardar("dos")
        self.envejecer()
        self.guardar("tres")
        self.assertEqual(self.guardadas(), ["uno", "dos"])

    def test_aparta_antes_de_un_borrado_grande(self):
        self.guardar("x")
        self.guardar("párrafo " * 60)
        self.guardar("ups")
        self.assertEqual(self.guardadas()[-1], ("párrafo " * 60).strip())

    def test_aparta_cuando_escribe_otra_persona(self):
        self.guardar("uno")
        self.guardar("de la abogada")
        self.client.force_login(self.usuario("procurador"))
        self.guardar("del procurador")
        version = self.escrito.versiones.first()
        self.assertEqual((version.texto, version.autor), ("de la abogada", self.abogada))

    def test_un_guardado_rechazado_no_crea_versiones(self):
        self.guardar("uno")
        respuesta = self.client.post(self.url("escrito_guardar"), {"titulo": "", "version": 1})
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(self.guardadas(), [])

    def test_recuperar_una_version_no_pierde_la_actual(self):
        self.guardar("original")
        self.guardar("cambiado")
        elegida = self.escrito.versiones.get()
        self.escrito.refresh_from_db()
        antes = self.escrito.version
        respuesta = self.client.post(self.url("version_restaurar", elegida.pk))
        self.assertRedirects(respuesta, self.url("escrito_editar"))
        self.escrito.refresh_from_db()
        self.assertEqual((self.escrito.texto, self.escrito.version), ("original", antes + 1))
        self.assertEqual(self.guardadas(), ["original", "cambiado"])
        self.assertEqual(self.escrito.versiones.first().motivo, VersionEscrito.Motivo.RESTAURAR)

    def test_historial_y_version_se_ven(self):
        self.guardar("primera")
        self.guardar("segunda")
        version = self.escrito.versiones.get()
        self.assertContains(self.client.get(self.url("historial")), "primera")
        self.assertContains(self.client.get(self.url("version", version.pk)), "<p>primera</p>")

    def test_una_version_de_otro_escrito_no_se_puede_usar(self):
        otro = Escrito.objects.create(expediente=self.causa, titulo="Otro")
        ajena = VersionEscrito.objects.create(
            escrito=otro, numero=1, titulo="Otro", fecha=timezone.now(),
        )
        for nombre in ("version", "version_word"):
            self.assertEqual(self.client.get(self.url(nombre, ajena.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("version_restaurar", ajena.pk)).status_code, 404)

    def test_exporta_a_word(self):
        self.guardar("para Word")
        respuesta = self.client.get(self.url("escrito_word"))
        self.assertIn('filename="demanda.docx"', respuesta["Content-Disposition"])
        contenido, _ = desde_docx(io.BytesIO(respuesta.content))
        self.assertEqual(texto(contenido), "para Word\n")

    def archivo(self, nombre="Contestación.docx", datos=None):
        return SimpleUploadedFile(nombre, datos or a_docx(COMPLETO))

    def test_importar_crea_un_escrito_nuevo(self):
        url = reverse("escrito_importar", args=[self.causa.pk])
        respuesta = self.client.post(url, {"archivo": self.archivo(), "fecha": "2026-11-28"})
        nuevo = Escrito.objects.get(titulo="Contestación")
        self.assertRedirects(respuesta, reverse("escrito_editar", args=[nuevo.pk]))
        self.assertEqual(nuevo.contenido, COMPLETO)
        self.assertIn("<h1", nuevo.html)
        self.assertIn("demanda", nuevo.busqueda)

    def test_reemplazar_guarda_antes_el_texto_actual(self):
        self.guardar("lo que estaba")
        respuesta = self.client.post(self.url("escrito_reemplazar"), {"archivo": self.archivo()})
        self.assertRedirects(respuesta, self.url("escrito_editar"))
        self.escrito.refresh_from_db()
        self.assertEqual(self.escrito.contenido, COMPLETO)
        self.assertEqual(self.guardadas(), ["lo que estaba"])

    def test_un_archivo_malo_no_cambia_nada(self):
        self.guardar("intacto")
        for archivo in (self.archivo("viejo.doc"), self.archivo("roto.docx", b"basura")):
            respuesta = self.client.post(self.url("escrito_reemplazar"), {"archivo": archivo})
            self.assertIn("archivo", respuesta.context["form"].errors)
        self.escrito.refresh_from_db()
        self.assertEqual(self.escrito.texto, "intacto")

    def test_sin_permiso_de_edicion_solo_se_mira_y_descarga(self):
        self.guardar("uno")
        self.guardar("dos")
        version = self.escrito.versiones.get()
        self.client.force_login(Usuario.objects.create_user("sin_rol"))
        self.assertEqual(self.client.post(self.url("version_restaurar", version.pk)).status_code, 403)
        self.assertEqual(self.client.get(self.url("escrito_word")).status_code, 403)
        self.assertEqual(self.client.get(self.url("escrito_reemplazar")).status_code, 403)

    @override_settings(LEX_DEMO=True)
    def test_en_la_demo_no_se_suben_documentos(self):
        for url in (self.url("escrito_reemplazar"), reverse("escrito_importar", args=[self.causa.pk])):
            self.assertEqual(self.client.post(url, {"archivo": self.archivo()}).status_code, 403)



class SangriaEInterlineadoTest(SimpleTestCase):
    def test_ida_y_vuelta_con_word(self):
        fin = chr(10)
        contenido = {"ops": [
            {"insert": "Primero"},
            {"insert": fin, "attributes": {"sangria": "1", "interlineado": "2", "align": "justify"}},
            {"insert": "Otro"}, {"insert": fin, "attributes": {"interlineado": "1"}},
        ]}
        archivo = a_docx(contenido)
        with zipfile.ZipFile(io.BytesIO(archivo)) as z:
            xml = z.read("word/document.xml").decode()
        self.assertIn('w:firstLine="709"', xml)
        self.assertIn('w:line="480"', xml)
        vuelta, _ = desde_docx(io.BytesIO(archivo))
        self.assertEqual(vuelta["ops"], contenido["ops"])

    def test_el_editor_solo_acepta_valores_conocidos(self):
        from .texto_enriquecido import delta_valido
        linea = "a" + chr(10)
        self.assertTrue(delta_valido({"ops": [{"insert": linea, "attributes": {"sangria": "1"}}]}))
        self.assertFalse(delta_valido({"ops": [{"insert": linea, "attributes": {"sangria": "9"}}]}))
        self.assertFalse(delta_valido({"ops": [{"insert": linea, "attributes": {"interlineado": "x"}}]}))
