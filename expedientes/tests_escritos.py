import json

from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .linea_de_tiempo import armar
from .models import Escrito, Expediente
from .texto_enriquecido import limpiar

TEXTO = {"ops": [{"insert": "Señor Juez:"}, {"insert": "\n", "attributes": {"align": "justify"}}]}


class LimpiezaTests(TestCase):
    def test_conserva_el_formato_del_editor(self):
        html = (
            '<h1>T</h1><p class="ql-align-justify ql-indent-1"><strong>a</strong> <em>b</em></p>'
            '<ol><li data-list="bullet"><span class="ql-ui"></span>c</li></ol>'
        )
        self.assertEqual(limpiar(html), html)

    def test_quita_lo_peligroso(self):
        sucio = (
            '<p onclick="x()" style="x" class="boton ql-align-center">a</p><script>x()</script>'
            '<img src=x onerror=x()><a href="javascript:x()">b</a><iframe></iframe>'
            '<li data-list="otro">c</li>'
        )
        limpio = limpiar(sucio)
        for prohibido in ("onclick", "style", "boton", "script", "x()", "img", "iframe", "otro"):
            self.assertNotIn(prohibido, limpio)
        self.assertIn('class="ql-align-center"', limpio)


class EscritoTests(TestCase):
    def setUp(self):
        self.causa = Expediente.objects.create(caratula="Causa", fuero="civil")
        self.abogada = self.usuario("abogado")
        self.client.force_login(self.abogada)
        self.escrito = Escrito.objects.create(expediente=self.causa, titulo="Demanda")

    def usuario(self, rol):
        return Usuario.objects.create_user(rol, password="x", rol=rol)

    def url(self, nombre, pk=None):
        return reverse(nombre, args=[pk or self.escrito.pk])

    def datos(self, **cambios):
        return {
            "titulo": "Demanda", "fecha": "2026-11-28", "hora": "10:30", "version": 1,
            "contenido": json.dumps(TEXTO), "html": "<p>Señor Juez:</p><script>x</script>",
            **cambios,
        }

    def recargar(self):
        self.escrito.refresh_from_db()
        return self.escrito

    def test_crear_lleva_al_editor(self):
        datos = {"titulo": "Cédula", "fecha": "2026-11-28", "hora": "09:00"}
        respuesta = self.client.post(self.url("escrito_nuevo", self.causa.pk), datos)
        escrito = Escrito.objects.get(titulo="Cédula")
        self.assertRedirects(respuesta, self.url("escrito_editar", escrito.pk))
        self.assertEqual(escrito.creado_por, self.abogada)

    def test_guardar_limpia_el_html_y_sube_la_version(self):
        respuesta = self.client.post(self.url("escrito_guardar"), self.datos())
        self.assertEqual(respuesta.json(), {"version": 2})
        escrito = self.recargar()
        self.assertEqual(escrito.contenido, TEXTO)
        self.assertEqual(escrito.html, "<p>Señor Juez:</p>")
        self.assertEqual((escrito.version, escrito.modificado_por), (2, self.abogada))

    def test_una_version_vieja_no_pisa_los_cambios(self):
        self.client.post(self.url("escrito_guardar"), self.datos(titulo="Primero"))
        respuesta = self.client.post(self.url("escrito_guardar"), self.datos(titulo="Segundo"))
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(self.recargar().titulo, "Primero")

    def test_ante_un_conflicto_se_puede_guardar_una_copia(self):
        respuesta = self.client.post(self.url("escrito_copiar"), self.datos(version=99))
        copia = Escrito.objects.exclude(pk=self.escrito.pk).get()
        self.assertEqual(respuesta.json()["url"], self.url("escrito_editar", copia.pk))
        self.assertEqual((copia.titulo, copia.contenido), ("Demanda (copia)", TEXTO))

    def test_rechaza_datos_invalidos_sin_guardar(self):
        invalidos = [
            {"titulo": ""}, {"fecha": "ayer"}, {"contenido": "no es json"},
            {"contenido": json.dumps({"ops": [{"insert": {"image": "x"}}]})},
            {"contenido": json.dumps({"ops": [{"insert": "x", "attributes": {"color": "red"}}]})},
        ]
        for cambio in invalidos:
            with self.subTest(cambio=cambio):
                respuesta = self.client.post(self.url("escrito_guardar"), self.datos(**cambio))
                self.assertEqual(respuesta.status_code, 400)
        self.assertEqual((self.recargar().version, self.escrito.titulo), (1, "Demanda"))

    def test_papelera_y_recuperacion(self):
        self.client.post(self.url("escrito_borrar"))
        self.assertIsNotNone(self.recargar().eliminado)
        self.assertEqual(armar(self.causa, self.abogada), [])
        self.assertEqual(self.client.get(self.url("escrito_ver")).status_code, 404)
        respuesta = self.client.post(self.url("escrito_guardar"), self.datos(version=2))
        self.assertEqual(respuesta.status_code, 409)
        self.assertContains(self.client.get(self.url("papelera", self.causa.pk)), "Demanda")
        self.client.post(self.url("escrito_recuperar"))
        self.assertIsNone(self.recargar().eliminado)

    def test_las_pantallas_cargan_y_el_contenido_va_escapado(self):
        self.escrito.contenido = {"ops": [{"insert": "</script><script>alert(1)</script>\n"}]}
        self.escrito.save()
        editor = self.client.get(self.url("escrito_editar"))
        self.assertNotContains(editor, "<script>alert(1)")
        self.assertContains(self.client.get(self.url("escrito_ver")), "Imprimir")
        self.assertContains(self.client.get(self.url("ficha", self.causa.pk)), "Demanda")

    def test_permisos(self):
        self.client.force_login(self.usuario("procurador"))
        self.assertEqual(self.client.get(self.url("escrito_editar")).status_code, 200)
        self.assertEqual(self.client.post(self.url("escrito_borrar")).status_code, 403)

        administrativo = self.usuario("administrativo")
        self.client.force_login(administrativo)
        self.assertEqual(self.client.get(self.url("escrito_ver")).status_code, 200)
        for nombre in ("escrito_editar", "escrito_guardar", "escrito_copiar", "escrito_borrar"):
            with self.subTest(nombre=nombre):
                respuesta = self.client.post(self.url(nombre), self.datos())
                self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(armar(self.causa, administrativo)[0].url, self.url("escrito_ver"))
        self.assertEqual(self.recargar().version, 1)
