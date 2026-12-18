import shutil
import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from agenda.models import Evento
from personas.models import Persona
from usuarios.models import Usuario

from .busqueda import buscar
from .linea_de_tiempo import armar
from .models import Documento, Expediente, Movimiento, Parte

HTMX = {"HTTP_HX_REQUEST": "true"}


def crear_usuario(rol):
    return Usuario.objects.create_user(rol, password="x", rol=rol)


def crear_causa(caratula, contraria="", **extra):
    causa = Expediente.objects.create(caratula=caratula, fuero="civil", **extra)
    if contraria:
        persona = Persona.objects.create(apellido=contraria)
        Parte.objects.create(expediente=causa, persona=persona, rol="contrario")
    return causa


class BusquedaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.perez = crear_causa("Pérez, Ana c/ Gómez, Luis s/ Daños", "Gómez", numero="LP-123")
        cls.gomez = crear_causa("Gómez, Raúl c/ Álvarez SA s/ Cobro", "Álvarez SA")
        cls.sucesion = crear_causa("Núñez, Eva s/ Sucesión")

    def assertEncuentra(self, texto, *esperadas):
        self.assertEqual(list(buscar(texto)), list(esperadas), texto)

    def test_ignora_acentos_y_mayusculas(self):
        self.assertEncuentra("PEREZ", self.perez)
        self.assertEncuentra("núñez", self.sucesion)
        self.assertEncuentra("nunez sucesion", self.sucesion)

    def test_actor_contra_demandado(self):
        self.assertEncuentra("pere c/ gom", self.perez)
        self.assertEncuentra("gom c/", self.gomez)
        self.assertEncuentra("c/ gom", self.perez)

    def test_busca_por_numero_y_por_partes_que_no_estan_en_la_caratula(self):
        testigo = Persona.objects.create(apellido="Zárate", dni="30111222")
        Parte.objects.create(expediente=self.sucesion, persona=testigo, rol="testigo")
        self.assertEncuentra("lp-123", self.perez)
        self.assertEncuentra("zarate", self.sucesion)
        self.assertEncuentra("30111222", self.sucesion)

    def test_caracteres_especiales_no_rompen(self):
        for texto in ("(", "c/ (", "* c/ [", "%"):
            list(buscar(texto))

    def test_orden_por_contraparte_deja_al_final_las_que_no_tienen(self):
        self.assertEqual(list(buscar(orden="contraparte")), [self.gomez, self.perez, self.sucesion])

    def test_cambiar_la_caratula_actualiza_la_busqueda(self):
        self.sucesion.caratula = "Otra cosa"
        self.sucesion.save(update_fields=["caratula"])
        self.assertEncuentra("otra", self.sucesion)


class PantallaTests(TestCase):
    def setUp(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        ajustes = override_settings(MEDIA_ROOT=carpeta)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.causa = crear_causa("Causa de prueba", "Contraria")
        self.abogada = crear_usuario("abogado")
        self.client.force_login(self.abogada)

    def url(self, nombre, pk=None):
        return reverse(nombre, args=[pk or self.causa.pk])

    def historia(self, **kwargs):
        return [i.titulo for i in armar(self.causa, self.abogada, **kwargs)]

    def cargar_historia(self):
        Movimiento.objects.create(expediente=self.causa, fecha=date(2026, 3, 1), descripcion="Segundo")
        Documento.objects.create(
            expediente=self.causa, titulo="Primero", fecha=date(2026, 1, 1),
            archivo=SimpleUploadedFile("a.pdf", b"x"),
        )
        Evento.objects.create(
            expediente=self.causa, tipo="vencimiento", titulo="Tercero",
            fecha=date(2026, 5, 1), responsable=self.abogada,
        )

    def test_historia_en_orden_de_lo_mas_viejo_a_lo_mas_nuevo(self):
        self.cargar_historia()
        self.assertEqual(self.historia(), ["Primero", "Segundo", "Tercero"])
        self.assertEqual(self.historia(descendente=True), ["Tercero", "Segundo", "Primero"])
        self.assertEqual(self.historia(tipo="archivo"), ["Primero"])

    def test_el_orden_elegido_queda_recordado(self):
        self.client.get(self.url("ficha"), {"orden": "desc"})
        self.assertEqual(self.client.get(self.url("ficha")).context["orden"], "desc")

    def test_todas_las_pantallas_cargan_completas_y_en_recuadro(self):
        self.cargar_historia()
        persona = Persona.objects.get()
        paginas = [
            reverse("lista"), self.url("ficha"), reverse("personas"),
            reverse("persona", args=[persona.pk]),
        ]
        formularios = [
            reverse("expediente_nuevo"), self.url("expediente_editar"), self.url("parte_nueva"),
            self.url("parte_borrar", self.causa.partes.get().pk),
            self.url("movimiento_nuevo"), self.url("documento_subir"), self.url("evento_nuevo"),
            self.url("movimiento_editar", self.causa.movimientos.get().pk),
            self.url("movimiento_borrar", self.causa.movimientos.get().pk),
            self.url("documento_editar", self.causa.documentos.get().pk),
            self.url("documento_borrar", self.causa.documentos.get().pk),
            self.url("evento_editar", self.causa.eventos.get().pk),
            self.url("evento_borrar", self.causa.eventos.get().pk),
            reverse("persona_nueva"), reverse("persona_editar", args=[persona.pk]),
        ]
        for url in paginas + formularios:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "<!doctype html>")
        for url in formularios:
            with self.subTest(recuadro=url):
                respuesta = self.client.get(url, **HTMX)
                self.assertContains(respuesta, "hx-post")
                self.assertNotContains(respuesta, "<!doctype html>")

    def test_la_busqueda_en_vivo_devuelve_solo_los_resultados(self):
        respuesta = self.client.get(reverse("lista"), {"q": "prueba"}, **HTMX)
        self.assertContains(respuesta, "Causa de prueba")
        self.assertNotContains(respuesta, "<!doctype html>")

    def test_crear_una_causa_lleva_a_su_ficha(self):
        datos = {"caratula": "Nueva", "fuero": "laboral", "estado": "tramite"}
        respuesta = self.client.post(reverse("expediente_nuevo"), datos, **HTMX)
        causa = Expediente.objects.get(caratula="Nueva")
        self.assertEqual(respuesta["HX-Redirect"], self.url("ficha", causa.pk))

    def test_un_error_se_muestra_y_no_guarda(self):
        respuesta = self.client.post(self.url("movimiento_nuevo"), {"fecha": ""}, **HTMX)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'role="alert"')
        self.assertFalse(Movimiento.objects.exists())

    def test_movimiento_queda_a_nombre_de_quien_lo_carga(self):
        self.client.post(
            self.url("movimiento_nuevo"), {"fecha": "2026-11-02", "descripcion": "Proveído"},
        )
        self.assertEqual(self.causa.movimientos.get().cargado_por, self.abogada)

    def test_editar_conserva_la_fecha_en_formato_del_navegador(self):
        movimiento = Movimiento.objects.create(
            expediente=self.causa, fecha=date(2026, 3, 9), descripcion="x",
        )
        respuesta = self.client.get(self.url("movimiento_editar", movimiento.pk))
        self.assertContains(respuesta, 'value="2026-03-09"')

    def test_subir_varios_archivos_a_la_vez(self):
        datos = {
            "fecha": "2026-11-02",
            "archivos": [SimpleUploadedFile("uno.pdf", b"1"), SimpleUploadedFile("dos.docx", b"2")],
        }
        self.assertEqual(self.client.post(self.url("documento_subir"), datos).status_code, 302)
        self.assertEqual(sorted(d.titulo for d in self.causa.documentos.all()), ["dos", "uno"])
        self.assertEqual({d.subido_por for d in self.causa.documentos.all()}, {self.abogada})

    def test_si_un_archivo_no_sirve_no_se_guarda_ninguno(self):
        datos = {
            "fecha": "2026-11-02",
            "archivos": [SimpleUploadedFile("uno.pdf", b"1"), SimpleUploadedFile("mal.exe", b"2")],
        }
        self.assertContains(self.client.post(self.url("documento_subir"), datos), "mal.exe")
        self.assertFalse(Documento.objects.exists())

    def test_agregar_una_parte_creando_la_persona(self):
        datos = {"rol": "cliente", "apellido": "Ruiz", "dni": "11.222.333"}
        self.assertEqual(self.client.post(self.url("parte_nueva"), datos).status_code, 302)
        self.assertEqual(self.causa.partes.get(rol="cliente").persona.dni, "11222333")

    def test_parte_rechaza_dni_repetido_persona_doble_y_rol_duplicado(self):
        existente = Persona.objects.get()
        Persona.objects.create(apellido="Otra", dni="11222333")
        casos = [
            {"rol": "cliente", "apellido": "Ruiz", "dni": "11222333"},
            {"rol": "cliente", "apellido": "Ruiz", "persona": existente.pk},
            {"rol": "contrario", "persona": existente.pk},
            {"rol": "cliente"},
        ]
        for datos in casos:
            with self.subTest(datos=datos):
                self.assertEqual(self.client.post(self.url("parte_nueva"), datos).status_code, 200)
        self.assertEqual(Parte.objects.count(), 1)
        self.assertEqual(Persona.objects.count(), 2)

    def test_marcar_cumplido_dos_veces_sigue_cumplido(self):
        evento = Evento.objects.create(
            expediente=self.causa, tipo="tarea", titulo="x",
            fecha=date(2026, 1, 1), responsable=self.abogada,
        )
        url = self.url("evento_marcar", evento.pk)
        self.assertEqual(self.client.get(url).status_code, 405)
        for _ in range(2):
            self.client.post(url, {"cumplido": "1"})
        evento.refresh_from_db()
        self.assertTrue(evento.cumplido)

    def test_borrar_pide_confirmacion(self):
        movimiento = Movimiento.objects.create(
            expediente=self.causa, fecha=date(2026, 1, 1), descripcion="x",
        )
        url = self.url("movimiento_borrar", movimiento.pk)
        self.client.get(url)
        self.assertTrue(Movimiento.objects.exists())
        self.client.post(url)
        self.assertFalse(Movimiento.objects.exists())


class PermisosDePantallaTests(TestCase):
    def setUp(self):
        self.causa = crear_causa("Causa")
        self.movimiento = Movimiento.objects.create(
            expediente=self.causa, fecha=date(2026, 1, 1), descripcion="x",
        )

    def test_sin_sesion_manda_a_ingresar(self):
        url = reverse("ficha", args=[self.causa.pk])
        self.assertRedirects(self.client.get(url), f"/ingresar/?next={url}")
        respuesta = self.client.get(reverse("lista"), HTTP_HX_CURRENT_URL="http://x/", **HTMX)
        self.assertTrue(respuesta["HX-Redirect"].startswith("/ingresar/"))

    def test_sin_rol_no_ve_nada(self):
        self.client.force_login(Usuario.objects.create_user("sinrol", password="x"))
        for url in (reverse("lista"), reverse("personas"), reverse("ficha", args=[self.causa.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_acciones_no_permitidas_se_rechazan_y_no_se_ofrecen(self):
        casos = {
            "procurador": [
                ("expediente_nuevo", None), ("parte_nueva", self.causa.pk),
                ("movimiento_borrar", self.movimiento.pk),
            ],
            "administrativo": [
                ("movimiento_nuevo", self.causa.pk), ("movimiento_editar", self.movimiento.pk),
                ("movimiento_borrar", self.movimiento.pk),
            ],
        }
        for rol, prohibidas in casos.items():
            self.client.force_login(crear_usuario(rol))
            ficha = self.client.get(reverse("ficha", args=[self.causa.pk]))
            for nombre, pk in prohibidas:
                url = reverse(nombre, args=[pk] if pk else [])
                with self.subTest(rol=rol, accion=nombre):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url).status_code, 403)
                    self.assertNotContains(ficha, f'href="{url}"')
        self.assertTrue(Movimiento.objects.exists())
