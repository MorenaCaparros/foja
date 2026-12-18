from django.test import TestCase
from django.urls import reverse

from expedientes.models import Escrito, Expediente, Parte
from expedientes.texto_enriquecido import delta_valido, limpiar
from personas.models import Persona
from usuarios.models import Usuario

from . import relleno
from .models import Modelo


def contenido(*ops):
    return {"ops": [{"insert": t, **({"attributes": a} if a else {})} for t, a in ops]}


def texto(delta):
    return "".join(op["insert"] for op in delta["ops"])


class RellenoTests(TestCase):
    def test_reemplaza_y_marca_lo_que_falta(self):
        nuevo, faltan, desconocidos = relleno.completar(
            contenido(("Autos {{caratula}}, N° {{ numero }}.\n", None)),
            {"caratula": "A c/ B", "numero": ""},
        )
        self.assertEqual(texto(nuevo), "Autos A c/ B, N° [FALTA: Número de causa].\n")
        self.assertEqual((faltan, desconocidos), (["Número de causa"], []))

    def test_variable_partida_por_el_formato_y_formato_conservado(self):
        nuevo, _, _ = relleno.completar(
            contenido(("Soy {{cli", {"bold": True}), ("ente}} hoy", None), ("\n", {"align": "center"})),
            {"cliente": "Ana"},
        )
        self.assertEqual(texto(nuevo), "Soy Ana hoy\n")
        self.assertEqual(nuevo["ops"][0], {"insert": "Soy ", "attributes": {"bold": True}})
        self.assertEqual(nuevo["ops"][1], {"insert": "Ana", "attributes": {"bold": True}})
        self.assertEqual(nuevo["ops"][-1], {"insert": "\n", "attributes": {"align": "center"}})
        self.assertTrue(delta_valido(nuevo))

    def test_no_interpreta_codigo_ni_vuelve_a_reemplazar(self):
        nuevo, _, desconocidos = relleno.completar(
            contenido(("{{ usuario.password }} {% now %} {{secreto}} {{cliente}}\n", None)),
            {"cliente": "{{numero}}", "numero": "no debe aparecer"},
        )
        self.assertEqual(texto(nuevo), "{{ usuario.password }} {% now %} {{secreto}} {{numero}}\n")
        self.assertEqual(desconocidos, ["secreto"])

    def test_html_con_listas_encabezados_y_escapado(self):
        html = relleno.a_html(contenido(
            ("Título", None), ("\n", {"header": 1}),
            ("<script>x</script>", {"bold": True}), ("\n", {"align": "justify", "indent": 1}),
            ("uno", None), ("\n", {"list": "bullet"}), ("dos", None), ("\n", {"list": "bullet"}),
            ("\nfin\n", None),
        ))
        self.assertEqual(html, (
            "<h1>Título</h1>"
            '<p class="ql-align-justify ql-indent-1"><strong>&lt;script&gt;x&lt;/script&gt;</strong></p>'
            '<ol><li data-list="bullet"><span class="ql-ui"></span>uno</li>'
            '<li data-list="bullet"><span class="ql-ui"></span>dos</li></ol>'
            "<p><br></p><p>fin</p>"
        ))
        self.assertEqual(limpiar(html), html)


class ModeloTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user(
            "abogada", password="x", rol="abogado", first_name="Eva", last_name="Luna",
        )
        self.client.force_login(self.abogada)
        self.causa = Expediente.objects.create(caratula="A c/ B", fuero="civil", numero="7")
        for apellido, nombre, dni in [("Ríos", "Ana", "11222333"), ("Sosa", "Juan", "")]:
            persona = Persona.objects.create(apellido=apellido, nombre=nombre, dni=dni)
            Parte.objects.create(expediente=self.causa, persona=persona, rol="cliente")
        base = contenido(("{{usuario}} por {{cliente}}, DNI {{cliente_dni}}\n", None))
        self.modelo = Modelo.objects.create(nombre="Base", categoria="escrito", contenido=base)

    def test_varios_clientes_y_un_dato_incompleto_no_se_completa_a_medias(self):
        datos = relleno.datos_de(self.causa, self.abogada)
        self.assertEqual(datos["cliente"], "Ana Ríos y Juan Sosa")
        self.assertEqual(datos["cliente_dni"], "")

    def test_crear_un_escrito_desde_el_modelo(self):
        url = reverse("modelo_usar", args=[self.causa.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        respuesta = self.client.post(
            url, {"modelo": self.modelo.pk, "titulo": "", "fecha": "2026-11-28"}, follow=True,
        )
        escrito = Escrito.objects.get()
        self.assertEqual(escrito.titulo, "Base")
        self.assertIn("Eva Luna por Ana Ríos y Juan Sosa", escrito.texto)
        self.assertIn("[FALTA: DNI del cliente]", escrito.html)
        self.assertContains(respuesta, "Completá a mano")
        self.modelo.refresh_from_db()
        self.assertIn("{{cliente}}", texto(self.modelo.contenido))

    def test_guardar_el_modelo_controla_la_version(self):
        url = reverse("modelo_guardar", args=[self.modelo.pk])
        datos = {
            "nombre": "Nuevo", "categoria": "oficio", "version": 1,
            "contenido": '{"ops": [{"insert": "x\\n"}]}', "html": "<p>x</p><script>1</script>",
        }
        self.assertEqual(self.client.post(url, datos).json(), {"version": 2})
        self.assertEqual(self.client.post(url, datos).status_code, 409)
        self.modelo.refresh_from_db()
        self.assertEqual((self.modelo.html, self.modelo.activo), ("<p>x</p>", False))

    def test_pantallas_y_permisos(self):
        for url in (reverse("modelos"), reverse("modelo_nuevo"),
                    reverse("modelo_editar", args=[self.modelo.pk])):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(
            Usuario.objects.create_user("adm", password="x", rol="administrativo")
        )
        self.assertEqual(self.client.get(reverse("modelos")).status_code, 200)
        for url in (reverse("modelo_editar", args=[self.modelo.pk]),
                    reverse("modelo_usar", args=[self.causa.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)


class PorTipoTests(TestCase):
    def setUp(self):
        self.client.force_login(
            Usuario.objects.create_user("abogada", password="x", rol="abogado"),
        )
        for nombre, categoria, activo in [
            ("Zeta", "escrito", True), ("Alfa", "escrito", True),
            ("Aviso", "cedula", True), ("Viejo", "oficio", False),
        ]:
            Modelo.objects.create(nombre=nombre, categoria=categoria, activo=activo)

    def test_la_lista_va_separada_por_tipo_y_sin_tipos_vacios(self):
        grupos = self.client.get(reverse("modelos")).context["grupos"]
        self.assertEqual(
            [(tipo, [m.nombre for m in modelos]) for tipo, modelos in grupos],
            [("Escrito", ["Alfa", "Zeta"]), ("Cédula", ["Aviso"]), ("Oficio", ["Viejo"])],
        )

    def test_al_usar_uno_se_elige_dentro_de_su_tipo_y_solo_activos(self):
        causa = Expediente.objects.create(caratula="Causa inventada", fuero="civil")
        respuesta = self.client.get(reverse("modelo_usar", args=[causa.pk]))
        self.assertContains(respuesta, '<optgroup label="Escrito">')
        self.assertContains(respuesta, '<optgroup label="Cédula">')
        self.assertNotContains(respuesta, "Viejo")
