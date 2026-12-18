from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import feriados
from agenda.models import DiaInhabil
from expedientes.models import Escrito, Expediente, Movimiento
from personas.models import Persona
from usuarios.models import Usuario

from . import registro
from .models import Cambio


class Base(TestCase):
    def setUp(self):
        self.jefa = Usuario.objects.create_superuser("jefa", password="clave-de-prueba", rol="admin")
        self.abogada = Usuario.objects.create_user(
            "abogada", password="clave-de-prueba", rol="abogado",
            first_name="Ana", last_name="Inventada",
        )
        self.causa = Expediente.objects.create(caratula="Causa inventada", fuero="civil")
        self.client.force_login(self.abogada)

    def pedido(self, accion, usuario=None):
        """Ejecuta `accion` como si ocurriera dentro de un pedido de `usuario`."""
        class Pedido:
            user = usuario or self.abogada

        return registro.Middleware(lambda _: accion())(Pedido())


class RegistroTests(Base):
    def test_fuera_de_un_pedido_no_se_anota(self):
        Persona.objects.create(apellido="Inventada")
        self.assertFalse(Cambio.objects.exists())

    def test_alta_desde_una_pantalla(self):
        self.client.post(reverse("movimiento_nuevo", args=[self.causa.pk]), {
            "fecha": "2026-03-01", "titulo": "Traslado", "descripcion": "Texto inventado",
        })
        cambio = Cambio.objects.get()
        self.assertEqual(cambio.accion, "alta")
        self.assertEqual(cambio.quien, "Ana Inventada")
        self.assertEqual(cambio.modelo, "expedientes.movimiento")
        self.assertEqual(cambio.expediente_id, self.causa.pk)
        self.assertEqual(cambio.campos, {})

    def test_cambio_guarda_antes_y_despues_en_palabras(self):
        def accion():
            self.causa.estado = "archivado"
            self.causa.responsable = self.abogada
            self.causa.save()

        self.pedido(accion)
        campos = Cambio.objects.get().campos
        self.assertEqual(campos["estado"], ["Estado", "En trámite", "Archivado"])
        self.assertEqual(campos["responsable"][1], "—")
        self.assertEqual(set(campos), {"estado", "responsable"})

    def test_guardar_sin_cambios_no_anota(self):
        self.pedido(self.causa.save)
        self.assertFalse(Cambio.objects.exists())

    def test_borrar_conserva_lo_que_tenia_aunque_sea_largo(self):
        texto = ("palabra " * 100).strip()
        movimiento = Movimiento.objects.create(
            expediente=self.causa, fecha=date(2026, 3, 1), descripcion=texto,
        )
        self.client.post(reverse("movimiento_borrar", args=[movimiento.pk]))
        cambio = Cambio.objects.get()
        self.assertEqual(cambio.accion, "baja")
        self.assertEqual(cambio.campos["descripcion"][1], texto)
        self.assertEqual(cambio.expediente_id, self.causa.pk)

    def test_borrar_una_causa_anota_tambien_lo_que_arrastra(self):
        Movimiento.objects.create(
            expediente=self.causa, fecha=date(2026, 3, 1), descripcion="x",
        )
        numero = self.causa.pk
        self.pedido(self.causa.delete, self.jefa)
        self.assertEqual(
            set(Cambio.objects.values_list("modelo", "expediente_id")),
            {("expedientes.expediente", numero), ("expedientes.movimiento", numero)},
        )

    def test_la_clave_no_se_copia(self):
        def accion():
            self.abogada.set_password("otra-clave-inventada")
            self.abogada.rol = "procurador"
            self.abogada.save()

        self.pedido(accion, self.jefa)
        cambio = Cambio.objects.get(modelo="usuarios.usuario")
        self.assertEqual(cambio.campos["password"], ["Clave", None, None])
        self.assertNotIn("pbkdf2", str(Cambio.objects.values_list("campos")))
        rol = Cambio.objects.get(modelo="estudios.membresia").campos["rol"]
        self.assertEqual(rol[1:], ["Abogado/a", "Procurador/a"])

    def test_ingresar_no_es_un_cambio(self):
        self.client.logout()
        self.client.post(reverse("login"), {"username": "abogada", "password": "clave-de-prueba"})
        self.assertIn("_auth_user_id", self.client.session)
        self.assertFalse(Cambio.objects.exists())

    def test_el_guardado_automatico_se_junta_en_una_linea(self):
        escrito = Escrito.objects.create(expediente=self.causa, titulo="Primero")

        def renombrar(titulo):
            escrito.titulo = titulo
            escrito.save()

        self.pedido(lambda: renombrar("Segundo"))
        self.pedido(lambda: renombrar("Tercero"))
        cambio = Cambio.objects.get()
        self.assertEqual(cambio.campos["titulo"][1:], ["Primero", "Tercero"])
        self.assertIsNotNone(cambio.hasta)

        # Otra persona, o la papelera, van aparte.
        self.pedido(lambda: renombrar("Cuarto"), self.jefa)
        escrito.eliminado = timezone.now()
        self.pedido(escrito.save, self.jefa)
        self.assertEqual(Cambio.objects.count(), 3)

    def test_pasado_un_rato_es_otra_linea(self):
        escrito = Escrito.objects.create(expediente=self.causa, titulo="Primero")
        escrito.titulo = "Segundo"
        self.pedido(escrito.save)
        Cambio.objects.update(cuando=timezone.now() - timedelta(hours=1), hasta=None)
        escrito.titulo = "Tercero"
        self.pedido(escrito.save)
        self.assertEqual(Cambio.objects.count(), 2)

    def test_importar_feriados_anota_una_sola_linea(self):
        dias = [(date(2026, 5, d), "Inventado", False) for d in (1, 4, 5)]
        feriados.guardar(2026, dias, feriados.PROVISORIO)
        self.assertFalse(Cambio.objects.exists())
        self.pedido(lambda: feriados.guardar(2026, dias, feriados.PROVISORIO))
        self.assertEqual(DiaInhabil.objects.count(), 3)
        self.assertIn("3 feriados", Cambio.objects.get().descripcion)


class PantallaTests(Base):
    def test_solo_quien_administra_la_ve(self):
        self.assertEqual(self.client.get(reverse("cambios")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inicio")), reverse("cambios"))
        self.client.logout()
        self.assertEqual(self.client.get(reverse("cambios")).status_code, 302)

    def test_muestra_y_filtra(self):
        self.pedido(lambda: Persona.objects.create(apellido="Primera"))
        self.pedido(
            lambda: Movimiento.objects.create(
                expediente=self.causa, fecha=date(2026, 3, 1), descripcion="Segunda",
            ), self.jefa,
        )
        self.client.force_login(self.jefa)
        url = reverse("cambios")
        todo = self.client.get(url)
        self.assertContains(todo, "Primera")
        self.assertContains(todo, "Segunda")
        for filtro in (f"causa={self.causa.pk}", f"usuario={self.jefa.pk}",
                       "tipo=expedientes.movimiento"):
            with self.subTest(filtro=filtro):
                pagina = self.client.get(f"{url}?{filtro}")
                self.assertContains(pagina, "Segunda")
                self.assertNotContains(pagina, "Primera")
        self.assertContains(self.client.get(f"{url}?accion=baja"), "No hay cambios")
        self.assertEqual(self.client.get(f"{url}?usuario=x&causa=%C2%B2").status_code, 200)

    def test_el_panel_tambien_queda_anotado(self):
        self.client.force_login(self.jefa)
        self.client.post(reverse("admin:agenda_diainhabil_add"), {
            "tipo": "asueto", "desde": "2026-06-01", "hasta": "2026-06-01", "motivo": "Inventado",
        })
        self.assertEqual(Cambio.objects.get().modelo, "agenda.diainhabil")
