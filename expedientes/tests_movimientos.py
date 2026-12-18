from datetime import date

from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .busqueda_global import buscar
from .forms import claves_usadas
from .models import Expediente, Movimiento


class MovimientosTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", rol=Usuario.Rol.ABOGADO)
        self.causa = Expediente.objects.create(caratula="Prueba c/ Ejemplo", fuero="civil")
        self.client.force_login(self.abogada)
        self.pegar = reverse("movimiento_pegar", args=[self.causa.pk])

    def datos(self, **cambios):
        return {
            "descripcion": "DESPACHO\r\n\r\n\r\n\r\nCórrase traslado.\xa0  ",
            "fecha": "2026-11-02", "titulo": "Traslado de la pericia",
            "palabras_clave": "Pericia, traslado,, pericia ;  plazo   corto",
            **cambios,
        }

    def test_pegar_guarda_titulo_claves_y_texto_prolijo(self):
        respuesta = self.client.post(self.pegar, self.datos())
        self.assertRedirects(respuesta, reverse("ficha", args=[self.causa.pk]))
        movimiento = self.causa.movimientos.get()
        self.assertEqual(movimiento.descripcion, "DESPACHO\n\nCórrase traslado.")
        self.assertEqual(movimiento.palabras_clave, "Pericia, traslado, plazo corto")
        self.assertEqual(movimiento.fecha, date(2026, 11, 2))
        self.assertEqual(movimiento.cargado_por, self.abogada)

    def test_pegar_pide_titulo_y_fecha_sin_suponerlos(self):
        formulario = self.client.get(self.pegar).context["form"]
        self.assertIsNone(formulario["fecha"].value())
        self.assertEqual(list(formulario.fields)[0], "descripcion")
        respuesta = self.client.post(self.pegar, self.datos(titulo="", fecha=""))
        self.assertEqual(set(respuesta.context["form"].errors), {"titulo", "fecha"})
        self.assertFalse(Movimiento.objects.exists())

    def test_la_ficha_muestra_titulo_claves_y_texto(self):
        self.client.post(self.pegar, self.datos())
        respuesta = self.client.get(reverse("ficha", args=[self.causa.pk]))
        item = respuesta.context["items"][0]
        self.assertEqual(item.titulo, "Traslado de la pericia")
        self.assertIn("DESPACHO", item.detalle)
        self.assertIn("plazo corto", item.texto_busqueda)
        self.assertContains(respuesta, "q=plazo%20corto")

    def test_sin_titulo_se_usa_la_primera_linea(self):
        movimiento = Movimiento(descripcion="Primera línea\nResto")
        self.assertEqual((movimiento.encabezado, movimiento.resto), ("Primera línea", "Resto"))

    def test_se_busca_por_titulo_claves_y_texto_sin_acentos(self):
        self.client.post(self.pegar, self.datos())
        for consulta in ("traslado pericia", "PLAZO CORTO", "corrase"):
            grupos = dict((nombre, filas) for nombre, filas, _ in buscar(consulta, self.abogada))
            self.assertEqual(grupos["Movimientos"][0].titulo, "Traslado de la pericia", consulta)

    def test_sugiere_las_claves_mas_usadas_sin_duplicar(self):
        for claves in ("Oficio", "oficio, embargo", "Óficio"):
            Movimiento.objects.create(
                expediente=self.causa, fecha=date(2026, 1, 1), descripcion="x", palabras_clave=claves,
            )
        sugeridas = claves_usadas()
        self.assertEqual(len(sugeridas), 2)
        self.assertEqual(sugeridas[1], "embargo")

    def test_sin_permiso_de_carga_no_se_puede_pegar(self):
        self.client.force_login(Usuario.objects.create_user("sin_rol"))
        self.assertEqual(self.client.post(self.pegar, self.datos()).status_code, 403)
        self.assertFalse(Movimiento.objects.exists())
