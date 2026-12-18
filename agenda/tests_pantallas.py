from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from expedientes.models import Escrito, Expediente, Movimiento
from usuarios.models import Usuario

from . import avisos, calendario
from .models import DiaInhabil, Evento

HTMX = {"HTTP_HX_REQUEST": "true"}


def dias(cantidad):
    return timezone.localdate() + timedelta(days=cantidad)


class Base(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.otro = Usuario.objects.create_user("otro", password="x", rol="procurador")
        self.client.force_login(self.abogada)

    def causa(self, caratula, hace=200, **extra):
        datos = {"fuero": "civil", "fecha_inicio": dias(-hace), "responsable": self.abogada}
        return Expediente.objects.create(caratula=caratula, **{**datos, **extra})

    def evento(self, titulo, cuando, **extra):
        datos = {"tipo": "vencimiento", "responsable": self.abogada}
        return Evento.objects.create(titulo=titulo, fecha=dias(cuando), **{**datos, **extra})


@override_settings(LEX_DIAS_AVISO=7, LEX_DIAS_DORMIDA=60)
class AvisosTests(Base):
    def titulos(self, eventos):
        return [e.titulo for e in eventos]

    def test_separa_atrasados_y_proximos_incluyendo_los_bordes(self):
        for titulo, cuando in [("ayer", -1), ("hoy", 0), ("limite", 7), ("lejos", 8)]:
            self.evento(titulo, cuando)
        self.evento("hecho", -3, cumplido=True)
        vencidos, proximos = avisos.pendientes()
        self.assertEqual(self.titulos(vencidos), ["ayer"])
        self.assertEqual(self.titulos(proximos), ["hoy", "limite"])

    def test_lo_atrasado_no_desaparece_por_viejo(self):
        self.evento("muy viejo", -900)
        self.assertEqual(self.titulos(avisos.pendientes()[0]), ["muy viejo"])

    def test_solo_lo_mio(self):
        self.evento("mio", 1)
        self.evento("ajeno", 1, responsable=self.otro)
        self.assertEqual(self.titulos(avisos.pendientes(self.abogada)[1]), ["mio"])

    def dormidas(self):
        return [c.caratula for c in avisos.dormidas()]

    def mover(self, causa, hace):
        Movimiento.objects.create(expediente=causa, fecha=dias(-hace), descripcion="x")

    def test_cuenta_desde_el_ultimo_movimiento(self):
        justo, antes = self.causa("justo 60"), self.causa("59")
        self.mover(justo, 60)
        self.mover(justo, 150)
        self.mover(antes, 59)
        self.assertEqual(self.dormidas(), ["justo 60"])

    def test_sin_movimientos_cuenta_desde_el_inicio_o_la_carga(self):
        self.causa("vieja sin nada", hace=100)
        self.causa("nueva", hace=5)
        self.causa("sin fecha, recien cargada", fecha_inicio=None)
        self.assertEqual(self.dormidas(), ["vieja sin nada"])

    def test_un_escrito_o_un_movimiento_futuro_no_la_despiertan(self):
        causa = self.causa("quieta", hace=100)
        Escrito.objects.create(expediente=causa, titulo="borrador")
        self.mover(causa, -5)
        self.assertEqual(self.dormidas(), ["quieta"])

    def test_solo_causas_en_tramite(self):
        for estado in ("paralizado", "archivado", "extrajudicial"):
            self.causa(estado, estado=estado)
        self.assertEqual(self.dormidas(), [])

    def test_pantalla_de_inicio_y_preferencia_recordada(self):
        self.evento("Pendiente ajeno", -1, responsable=self.otro)
        self.causa("Causa quieta")
        inicio = self.client.get(reverse("inicio"))
        self.assertContains(inicio, "Pendiente ajeno")
        self.assertContains(inicio, "Causa quieta")
        self.client.get(reverse("inicio"), {"ver": "mio"})
        self.assertNotContains(self.client.get(reverse("inicio")), "Pendiente ajeno")

    def test_ingresar_lleva_al_inicio(self):
        self.client.logout()
        respuesta = self.client.post(reverse("login"), {"username": "abogada", "password": "x"})
        self.assertRedirects(respuesta, "/")

    def test_sin_rol_no_se_ve_ningun_dato(self):
        self.evento("Secreto", 1)
        self.causa("Reservada")
        self.client.force_login(Usuario.objects.create_user("sinrol", password="x"))
        inicio = self.client.get(reverse("inicio"))
        self.assertNotContains(inicio, "Secreto")
        self.assertNotContains(inicio, "Reservada")
        self.assertEqual(self.client.get(reverse("agenda")).status_code, 403)


class CalendarioTests(Base):
    def test_semanas_de_lunes_a_domingo_con_inhabiles_y_eventos(self):
        DiaInhabil.objects.create(
            tipo="feria", motivo="Feria", desde=date(2026, 12, 30), hasta=date(2027, 1, 2),
        )
        Evento.objects.create(
            tipo="tarea", titulo="x", fecha=date(2027, 1, 1), responsable=self.abogada,
        )
        semanas = calendario.armar(date(2027, 1, 1), Evento.objects.all())
        self.assertTrue(all(s[0].fecha.weekday() == 0 and len(s) == 7 for s in semanas))
        por_fecha = {d.fecha: d for s in semanas for d in s}
        self.assertEqual(len(por_fecha[date(2027, 1, 1)].eventos), 1)
        marcados = [f.day for f, d in por_fecha.items() if d.inhabiles]
        self.assertEqual(marcados, [30, 31, 1, 2])

    def test_cambio_de_anio_y_mes_invalido(self):
        self.assertEqual(calendario.correr_mes(date(2026, 12, 1), 1), date(2027, 1, 1))
        self.assertEqual(calendario.correr_mes(date(2027, 1, 1), -1), date(2026, 12, 1))
        actual = timezone.localdate().replace(day=1)
        for texto in (None, "", "x", "2026-13", "1-1", "99999-01", "2026-01-01"):
            with self.subTest(texto=texto):
                self.assertEqual(calendario.leer_mes(texto), actual)
                respuesta = self.client.get(reverse("agenda"), {"mes": texto or ""})
                self.assertEqual(respuesta.status_code, 200)

    def test_muestra_y_filtra(self):
        self.evento("Mi audiencia", 0, tipo="audiencia")
        self.evento("Tarea ajena", 0, tipo="tarea", responsable=self.otro)
        url = reverse("agenda")
        self.assertContains(self.client.get(url), "Tarea ajena")
        self.assertNotContains(self.client.get(url, {"quien": "mio"}), "Tarea ajena")
        self.assertNotContains(self.client.get(url, {"tipo": "tarea"}), "Mi audiencia")

    def datos(self, **extra):
        return {
            "tipo": "tarea", "titulo": "Nueva", "fecha": "2026-12-03",
            "responsable": self.abogada.pk, **extra,
        }

    def test_agendar_desde_un_dia_con_o_sin_causa(self):
        url = reverse("agendar") + "?fecha=2026-12-03"
        formulario = self.client.get(url, **HTMX)
        self.assertContains(formulario, 'value="2026-12-03"')
        self.assertContains(formulario, f'hx-post="{url}"')
        self.client.post(url, self.datos(expediente=""))
        causa = self.causa("Con causa")
        self.client.post(url, self.datos(titulo="Otra", expediente=causa.pk))
        self.assertIsNone(Evento.objects.get(titulo="Nueva").expediente)
        self.assertEqual(Evento.objects.get(titulo="Otra").expediente, causa)

    def test_la_causa_de_la_ficha_viene_elegida_y_se_busca_otra(self):
        causa = self.causa("Pérez c/ Gómez")
        formulario = self.client.get(reverse("evento_nuevo", args=[causa.pk]))
        self.assertContains(formulario, f'value="{causa.pk}" checked')
        resultados = self.client.get(reverse("agenda_causas"), {"buscar": "gomez"})
        self.assertContains(resultados, "Pérez c/ Gómez")

    def test_vuelve_a_la_pantalla_de_origen_y_nunca_afuera(self):
        url = reverse("agendar")
        origen = "http://testserver/agenda/?mes=2026-12"
        respuesta = self.client.post(url, self.datos(), HTTP_HX_CURRENT_URL=origen, **HTMX)
        self.assertEqual(respuesta["HX-Redirect"], origen)
        evento = Evento.objects.get()
        marcar = reverse("evento_marcar", args=[evento.pk])
        respuesta = self.client.post(marcar, {"cumplido": "1", "volver": "https://malo.example/"})
        self.assertEqual(respuesta["Location"], reverse("agenda"))
        respuesta = self.client.post(marcar, {"cumplido": "0", "volver": "/?ver=mio"})
        self.assertEqual(respuesta["Location"], "/?ver=mio")

    def test_borrar_solo_se_ofrece_a_quien_puede(self):
        evento = self.evento("x", 1)
        editar = reverse("evento_editar", args=[evento.pk])
        borrar = reverse("evento_borrar", args=[evento.pk])
        self.assertContains(self.client.get(editar), borrar)
        self.client.force_login(self.otro)
        self.assertNotContains(self.client.get(editar), borrar)
        self.assertEqual(self.client.post(borrar).status_code, 403)
