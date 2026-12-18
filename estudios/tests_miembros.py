"""Registro, invitaciones y reglas para sacar personas, con foco en que nadie se cuele."""

import re
from datetime import date, timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Evento
from expedientes.models import Expediente
from usuarios.models import Usuario

from . import actual, miembros
from .middleware import CLAVE_SESION
from .models import Estudio, Invitacion, Membresia, PedidoDeBaja

CLAVE = "clave-de-prueba-larga"


class Base(TestCase):
    def setUp(self):
        self.estudio = Estudio.objects.create(nombre="Estudio Prueba", tipo="equipo")

    def persona(self, nombre, rol, estudio=None):
        with actual.activar(estudio or self.estudio):
            return Usuario.objects.create_user(
                nombre, password=CLAVE, rol=rol, first_name=nombre.capitalize(),
                email=f"{nombre}@ejemplo.test",
            )

    def m(self, usuario, estudio=None):
        return Membresia.objects.get(estudio=estudio or self.estudio, usuario=usuario)


class ReglasTests(Base):
    def setUp(self):
        super().setUp()
        self.ana = self.persona("ana", "admin")
        self.beto = self.persona("beto", "procurador")

    def test_el_ultimo_admin_no_se_va_ni_deja_de_serlo(self):
        with self.assertRaises(miembros.NoSePuede):
            miembros.irse(self.m(self.ana))
        with self.assertRaises(miembros.NoSePuede):
            miembros.cambiar_rol(self.m(self.ana), "abogado", self.ana)
        self.assertTrue(self.m(self.ana).activa)

    def test_admin_saca_a_quien_no_es_admin_y_le_pasa_sus_cosas(self):
        with actual.activar(self.estudio):
            causa = Expediente.objects.create(caratula="X c/ Y", fuero="civil", responsable=self.beto)
            evento = Evento.objects.create(tipo="tarea", titulo="t", fecha=date(2027, 1, 1),
                                           responsable=self.beto)
        miembros.sacar(self.m(self.beto), self.ana, reasignar_a=self.ana)
        self.assertFalse(self.m(self.beto).activa)
        causa.refresh_from_db()
        evento.refresh_from_db()
        self.assertEqual((causa.responsable, evento.responsable), (self.ana, self.ana))

    def test_quien_sale_deja_de_sincronizar_y_suelta_el_drive(self):
        from agenda.models import ConexionGoogle
        from drive.models import ConexionDrive

        with actual.activar(self.estudio):
            ConexionGoogle.objects.create(usuario=self.beto, token_cifrado="x", calendario_id="c")
            ConexionDrive.objects.create(token_cifrado="x", conectada_por=self.beto)
        miembros.sacar(self.m(self.beto), self.ana)
        with actual.activar(self.estudio):
            self.assertFalse(ConexionGoogle.objects.get(usuario=self.beto).token_cifrado)
            self.assertFalse(ConexionDrive.objects.get().conectada)
        self.assertTrue(any("Google Drive" in m.subject for m in mail.outbox))

    def test_quien_no_es_admin_no_saca_ni_invita(self):
        cami = self.persona("cami", "abogado")
        with self.assertRaises(miembros.NoSePuede):
            miembros.sacar(self.m(cami), self.beto)
        with self.assertRaises(miembros.NoSePuede):
            miembros.invitar(self.estudio.pk, "x@ejemplo.test", "admin", self.beto)
        with self.assertRaises(miembros.NoSePuede):
            miembros.cambiar_rol(self.m(self.beto), "admin", self.beto)

    def test_no_se_reasigna_a_alguien_de_otro_estudio(self):
        ajena = self.persona("ajena", "admin", Estudio.objects.create(nombre="Otro"))
        with self.assertRaises(miembros.NoSePuede):
            miembros.sacar(self.m(self.beto), self.ana, reasignar_a=ajena)
        self.assertTrue(self.m(self.beto).activa)

    def test_a_un_admin_no_lo_saca_otro_admin_solo(self):
        dani = self.persona("dani", "admin")
        with self.assertRaises(miembros.NoSePuede):
            miembros.sacar(self.m(dani), self.ana)
        with self.assertRaises(miembros.NoSePuede):
            miembros.cambiar_rol(self.m(dani), "procurador", self.ana)

    def test_con_dos_admins_decide_soporte(self):
        dani = self.persona("dani", "admin")
        soporte = Usuario.objects.create_superuser("soporte", "soporte@ejemplo.test", CLAVE)
        pedido = miembros.pedir_baja_admin(self.m(dani), self.ana)
        self.assertTrue(pedido.para_soporte)
        self.assertTrue(any("soporte@ejemplo.test" in c.to for c in mail.outbox))
        # Ni quien pidió ni la persona pueden confirmarlo.
        for alguien in (self.ana, dani):
            with self.assertRaises(miembros.NoSePuede):
                miembros.confirmar_baja(pedido, alguien)
        self.assertTrue(self.m(dani).activa)
        with actual.ninguno():
            miembros.confirmar_baja(PedidoDeBaja.todos.get(pk=pedido.pk), soporte)
        self.assertFalse(self.m(dani).activa)

    def test_con_tres_admins_confirma_un_tercero(self):
        dani, eli = self.persona("dani", "admin"), self.persona("eli", "admin")
        pedido = miembros.pedir_baja_admin(self.m(dani), self.ana)
        self.assertFalse(pedido.para_soporte)
        with self.assertRaises(miembros.NoSePuede):
            miembros.confirmar_baja(pedido, self.ana)
        with self.assertRaises(miembros.NoSePuede):
            miembros.confirmar_baja(pedido, dani)
        with self.assertRaises(miembros.NoSePuede):  # quien no es admin tampoco
            miembros.confirmar_baja(pedido, self.beto)
        miembros.confirmar_baja(pedido, eli)
        self.assertFalse(self.m(dani).activa)

    def test_el_estudio_puede_elegir_que_siempre_decida_soporte(self):
        self.estudio.baja_de_admin = Estudio.BajaDeAdmin.SOPORTE
        self.estudio.save()
        dani, eli = self.persona("dani", "admin"), self.persona("eli", "admin")
        pedido = miembros.pedir_baja_admin(self.m(dani), self.ana)
        self.assertTrue(pedido.para_soporte)
        with self.assertRaises(miembros.NoSePuede):
            miembros.confirmar_baja(pedido, eli)

    def test_el_pedido_vence_y_solo_lo_anula_quien_lo_pidio(self):
        dani, eli = self.persona("dani", "admin"), self.persona("eli", "admin")
        pedido = miembros.pedir_baja_admin(self.m(dani), self.ana)
        with self.assertRaises(miembros.NoSePuede):
            miembros.anular_baja(pedido, dani)  # la persona no frena su propia salida
        with actual.activar(self.estudio):
            PedidoDeBaja.objects.filter(pk=pedido.pk).update(vence=timezone.now() - timedelta(seconds=1))
        pedido.refresh_from_db()
        with self.assertRaises(miembros.NoSePuede):
            miembros.confirmar_baja(pedido, eli)
        self.assertTrue(self.m(dani).activa)

    def test_admin_puede_dejar_de_serlo_si_hay_otro(self):
        dani = self.persona("dani", "admin")
        miembros.cambiar_rol(self.m(dani), "abogado", dani)
        self.assertEqual(self.m(dani).rol, "abogado")


class PantallasTests(Base):
    def setUp(self):
        super().setUp()
        self.ana = self.persona("ana", "admin")
        self.beto = self.persona("beto", "procurador")
        self.client.force_login(self.ana)

    def test_sacar_pide_la_clave(self):
        datos = {"accion": "sacar", "persona": self.beto.pk}
        self.client.post("/estudio/personas/", {**datos, "clave": "otra"})
        self.assertTrue(self.m(self.beto).activa)
        self.client.post("/estudio/personas/", {**datos, "clave": CLAVE})
        self.assertFalse(self.m(self.beto).activa)

    def test_quien_sale_deja_de_ver_el_estudio_enseguida(self):
        with actual.activar(self.estudio):
            causa = Expediente.objects.create(caratula="Causa reservada", fuero="civil")
        otro = self.client_class()
        otro.force_login(self.beto)
        self.assertContains(otro.get(f"/causas/{causa.pk}/"), "Causa reservada")
        self.client.post("/estudio/personas/", {"accion": "sacar", "persona": self.beto.pk, "clave": CLAVE})
        respuesta = otro.get(f"/causas/{causa.pk}/")
        self.assertNotContains(respuesta, "Causa reservada")
        self.assertContains(respuesta, "No estás en ningún estudio")

    def test_un_procurador_no_ve_acciones_ni_puede_usarlas(self):
        self.client.force_login(self.beto)
        respuesta = self.client.get("/estudio/personas/")
        self.assertNotContains(respuesta, "Sacar del estudio")
        self.client.post("/estudio/personas/", {"accion": "invitar", "email": "x@ejemplo.test", "rol": "admin"})
        with actual.activar(self.estudio):
            self.assertFalse(Invitacion.objects.exists())

    def test_invitacion_crea_cuenta_y_suma_con_el_rol(self):
        self.client.post("/estudio/personas/", {"accion": "invitar", "email": "Nueva@Ejemplo.test", "rol": "abogado"})
        enlace = re.search(r"http://testserver(/invitacion/\S+/)", mail.outbox[-1].body).group(1)
        anonimo = self.client_class()
        respuesta = anonimo.post(enlace, {
            "first_name": "Nueva", "last_name": "Persona", "username": "nueva",
            "password1": CLAVE, "password2": CLAVE, "acepto": "on",
        })
        self.assertRedirects(respuesta, "/", fetch_redirect_response=False)
        nueva = Usuario.objects.get(username="nueva")
        self.assertEqual((nueva.email, self.m(nueva).rol), ("nueva@ejemplo.test", "abogado"))
        # Un solo uso.
        self.assertEqual(self.client_class().get(enlace).status_code, 410)

    def test_invitacion_a_alguien_con_cuenta_suma_un_segundo_estudio(self):
        otro_estudio = Estudio.objects.create(nombre="Estudio propio")
        cami = self.persona("cami", "admin", otro_estudio)
        with actual.activar(self.estudio):
            inv = Invitacion.objects.create(email=cami.email, rol="abogado", invitada_por=self.ana)
        cliente = self.client_class()
        cliente.force_login(cami)
        cliente.post(f"/invitacion/{inv.codigo}/")
        self.assertEqual(self.m(cami).rol, "abogado")
        self.assertEqual(self.m(cami, otro_estudio).rol, "admin")
        self.assertEqual(cliente.session[CLAVE_SESION], self.estudio.pk)

    def test_la_invitacion_solo_la_acepta_la_cuenta_de_ese_correo(self):
        otro_estudio = Estudio.objects.create(nombre="Estudio propio")
        cami = self.persona("cami", "admin", otro_estudio)
        with actual.activar(self.estudio):
            inv = Invitacion.objects.create(email="otra@ejemplo.test", rol="abogado", invitada_por=self.ana)
        cliente = self.client_class()
        cliente.force_login(cami)
        self.assertContains(cliente.get(f"/invitacion/{inv.codigo}/"), "solo la puede aceptar")
        cliente.post(f"/invitacion/{inv.codigo}/")
        self.assertFalse(Membresia.objects.filter(estudio=self.estudio, usuario=cami).exists())

    def test_cabeceras_de_seguridad(self):
        respuesta = self.client.get("/")
        self.assertIn("script-src 'self'", respuesta["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", respuesta["Content-Security-Policy"])

    def test_el_panel_de_soporte_no_es_para_admins_de_estudio(self):
        self.assertNotEqual(self.client.get("/admin/estudios/pedidodebaja/").status_code, 200)
        self.assertNotEqual(self.client.get("/admin/estudios/estudio/").status_code, 200)


@override_settings(LEX_REGISTRO_ABIERTO=True)
class RegistroTests(TestCase):
    DATOS = {
        "first_name": "Vale", "last_name": "Prueba", "email": "Vale@Ejemplo.test",
        "estudio": "Estudio Vale", "tipo": "individual", "username": "vale",
        "password1": CLAVE, "password2": CLAVE, "acepto": "on",
    }

    def test_registro_con_confirmacion_de_correo(self):
        respuesta = self.client.post("/registro/", self.DATOS)
        self.assertContains(respuesta, "Revisá tu correo")
        vale = Usuario.objects.get(username="vale")
        self.assertFalse(vale.is_active)
        self.assertFalse(Estudio.objects.filter(nombre="Estudio Vale").exists())
        self.assertFalse(self.client.login(username="vale", password=CLAVE))

        enlace = re.search(r"http://testserver(/registro/confirmar/\S+/)", mail.outbox[-1].body).group(1)
        self.assertRedirects(self.client.get(enlace), "/", fetch_redirect_response=False)
        estudio = Estudio.objects.get(nombre="Estudio Vale")
        self.assertEqual(Membresia.objects.get(estudio=estudio).rol, "admin")
        # Volver a usar el enlace no crea otro estudio.
        self.client.logout()
        self.client.get(enlace)
        self.assertEqual(Estudio.objects.filter(nombre="Estudio Vale").count(), 1)

    def test_enlace_alterado_no_sirve(self):
        self.client.post("/registro/", self.DATOS)
        enlace = re.search(r"http://testserver(/registro/confirmar/\S+/)", mail.outbox[-1].body).group(1)
        self.assertEqual(self.client.get(enlace.replace(":", "x", 1)).status_code, 400)

    def test_correo_existente_no_dice_nada_en_pantalla(self):
        Usuario.objects.create_user("previa", email="vale@ejemplo.test", password=CLAVE)
        respuesta = self.client.post("/registro/", self.DATOS)
        self.assertContains(respuesta, "Revisá tu correo")
        self.assertFalse(Usuario.objects.filter(username="vale").exists())
        self.assertIn("ya tenés una cuenta", mail.outbox[-1].subject)

    def test_trampa_para_programas(self):
        self.client.post("/registro/", {**self.DATOS, "sitio": "http://spam.test"})
        self.assertFalse(Usuario.objects.filter(username="vale").exists())
        self.assertEqual(mail.outbox, [])

    def test_sin_aceptar_los_terminos_no_se_crea(self):
        datos = {**self.DATOS}
        del datos["acepto"]
        respuesta = self.client.post("/registro/", datos)
        self.assertContains(respuesta, "hay que aceptarlos")
        self.assertFalse(Usuario.objects.filter(username="vale").exists())

    def test_terminos_y_privacidad_son_publicos(self):
        for direccion in ("/terminos/", "/privacidad/"):
            self.assertEqual(self.client.get(direccion).status_code, 200)
        self.assertContains(self.client.get("/ingresar/"), 'href="/privacidad/"')

    @override_settings(LEX_REGISTRO_ABIERTO=False)
    def test_registro_cerrado(self):
        self.assertEqual(self.client.get("/registro/").status_code, 404)


@override_settings(LEX_DOBLE_FACTOR_ADMINS=True)
class DobleFactorAdminsTests(Base):
    def test_admin_sin_doble_factor_solo_puede_activarlo(self):
        ana = self.persona("ana", "admin")
        self.client.force_login(ana)
        self.assertRedirects(self.client.get("/causas/"), "/cuenta/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/cuenta/").status_code, 200)

    def test_quien_no_es_admin_sigue_igual(self):
        self.client.force_login(self.persona("beto", "procurador"))
        self.assertEqual(self.client.get("/causas/").status_code, 200)


class SinAtajosParaSacarAdminsTests(Base):
    """Lo que encontró la revisión de seguridad del 02/12/2026."""

    def setUp(self):
        super().setUp()
        self.ana = self.persona("ana", "admin")
        self.dani = self.persona("dani", "admin")
        self.eli = self.persona("eli", "admin")
        self.beto = self.persona("beto", "procurador")

    def test_un_admin_nombrado_despues_del_pedido_no_lo_confirma(self):
        ahora = timezone.now()
        Membresia.objects.filter(estudio=self.estudio, rol="admin").update(admin_desde=ahora - timedelta(minutes=2))
        pedido = miembros.pedir_baja_admin(self.m(self.dani), self.ana)
        with actual.activar(self.estudio):
            PedidoDeBaja.objects.filter(pk=pedido.pk).update(creado=ahora - timedelta(minutes=1))
        pedido.refresh_from_db()
        mail.outbox.clear()
        miembros.cambiar_rol(self.m(self.beto), "admin", self.ana)
        # Los demás admins se enteran de que hay un admin nuevo.
        self.assertTrue(any("dani@ejemplo.test" in c.to for c in mail.outbox))
        with self.assertRaises(miembros.NoSePuede):
            miembros.confirmar_baja(pedido, self.beto)
        self.assertTrue(self.m(self.dani).activa)
        miembros.confirmar_baja(pedido, self.eli)  # quien ya era admin, sí
        self.assertFalse(self.m(self.dani).activa)

    def test_admin_desde_sigue_al_rol(self):
        self.assertIsNotNone(self.m(self.ana).admin_desde)
        self.assertIsNone(self.m(self.beto).admin_desde)
        miembros.cambiar_rol(self.m(self.dani), "abogado", self.dani)
        self.assertIsNone(self.m(self.dani).admin_desde)

    def test_decide_soporte_no_se_deshace_desde_el_estudio(self):
        self.estudio.baja_de_admin = Estudio.BajaDeAdmin.SOPORTE
        self.estudio.save()
        self.client.force_login(self.ana)
        self.client.post(reverse("personas_estudio"), {
            "accion": "config", "nombre": self.estudio.nombre, "baja_de_admin": "otro_admin",
        })
        self.estudio.refresh_from_db()
        self.assertEqual(self.estudio.baja_de_admin, Estudio.BajaDeAdmin.SOPORTE)
