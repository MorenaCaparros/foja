from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Evento
from personas.models import Persona
from usuarios.models import Usuario

from .models import Expediente, Movimiento, Parte


class ListadosTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.usuario)
        self.hoy = timezone.localdate()
        self.uno = Expediente.objects.create(
            caratula="Causa Alfa", numero="1", fuero="civil", juzgado="Juzgado Inventado 1",
        )
        self.dos = Expediente.objects.create(
            caratula="=Causa Beta", fuero="laboral", responsable=self.usuario,
        )
        self.archivada = Expediente.objects.create(
            caratula="Causa Archivada", fuero="civil", estado="archivado",
        )
        persona = Persona.objects.create(nombre="Cliente", apellido="Inventado")
        Parte.objects.create(expediente=self.uno, persona=persona, rol="cliente")
        Movimiento.objects.create(expediente=self.uno, fecha=self.hoy, descripcion="x")

    def pedir(self, **datos):
        return self.client.get(reverse("listados"), datos)

    def test_causas_agrupadas_por_juzgado_sin_archivadas(self):
        respuesta = self.pedir()
        self.assertEqual(
            [titulo for titulo, _ in respuesta.context["resultado"]],
            ["Sin juzgado cargado", "Juzgado Inventado 1"],
        )
        self.assertContains(respuesta, "Inventado")
        self.assertNotContains(respuesta, "Causa Archivada")

    def test_filtra_y_agrupa_por_responsable(self):
        respuesta = self.pedir(ver="pantalla", fuero="laboral", agrupar="responsable")
        self.assertEqual(respuesta.context["cantidad"], 1)
        self.assertContains(respuesta, "Causa Beta")
        respuesta = self.pedir(ver="pantalla", estado="archivado")
        self.assertContains(respuesta, "Causa Archivada")

    def test_la_planilla_no_deja_pasar_formulas(self):
        respuesta = self.pedir(ver="excel")
        self.assertEqual(respuesta["Content-Type"], "text/csv; charset=utf-8")
        texto = respuesta.content.decode("utf-8-sig")
        self.assertIn("'=Causa Beta", texto)
        self.assertIn(f"{self.hoy:%d/%m/%Y}", texto)

    def test_agenda_de_la_semana_con_lo_atrasado(self):
        for dias, titulo, cumplido in [
            (-30, "Atrasado", False), (-30, "Viejo hecho", True), (3, "Proximo", False),
            (20, "Lejano", False),
        ]:
            Evento.objects.create(
                tipo="tarea", titulo=titulo, fecha=self.hoy + timedelta(days=dias),
                cumplido=cumplido, expediente=self.uno, responsable=self.usuario,
            )
        respuesta = self.pedir(que="agenda")
        self.assertEqual(
            [e.titulo for e in respuesta.context["resultado"]], ["Atrasado", "Proximo"],
        )

    def test_rango_invalido(self):
        respuesta = self.pedir(
            que="agenda", ver="pantalla", desde="2026-05-01", hasta="2026-04-01",
        )
        self.assertContains(respuesta, "No puede ser anterior")

    def test_pide_ingresar_y_permisos(self):
        sin_rol = Usuario.objects.create_user("sinrol", password="x")
        self.client.force_login(sin_rol)
        self.assertEqual(self.pedir().status_code, 403)
        self.client.logout()
        self.assertEqual(self.pedir().status_code, 302)
