import base64
import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.hashers import make_password
from django.test import TestCase, override_settings

from agenda.google.cliente import ErrorGoogle
from usuarios import google_ingreso
from usuarios.models import Usuario

from . import actual
from .models import Estudio, Invitacion, Membresia

CLAVE = "clave-de-prueba-larga-123"
CLIENTE = "cliente-prueba.apps.googleusercontent.com"
GUARDADO = {"estado": "e", "verificador": "v", "unico": "nonce-1", "redireccion": "http://testserver/x/"}


def _token(**cambios):
    datos = {
        "iss": "https://accounts.google.com", "aud": CLIENTE, "exp": time.time() + 300,
        "nonce": "nonce-1", "sub": "1234567890", "email": "Ana@Gmail.test",
        "email_verified": True, "given_name": "Ana", "family_name": "Prueba", **cambios,
    }
    cuerpo = base64.urlsafe_b64encode(json.dumps(datos).encode()).decode().rstrip("=")
    return f"cabecera.{cuerpo}.firma"


def _transporte(**cambios):
    return lambda *a: (200, {"id_token": _token(**cambios), "access_token": "x"})


@override_settings(LEX_GOOGLE_CLIENT_ID=CLIENTE, LEX_GOOGLE_CLIENT_SECRET="s")
class IdentidadTests(TestCase):
    def test_cuenta_valida(self):
        datos = google_ingreso.identidad("codigo", GUARDADO, _transporte())
        self.assertEqual(datos, {"sub": "1234567890", "email": "ana@gmail.test", "nombre": "Ana", "apellido": "Prueba"})

    def test_rechaza_lo_que_no_corresponde(self):
        for cambio in ({"aud": "otro"}, {"nonce": "otro"}, {"exp": time.time() - 1},
                       {"iss": "https://otro.test"}, {"email_verified": False}, {"sub": ""}):
            with self.subTest(cambio=cambio), self.assertRaises(ErrorGoogle):
                google_ingreso.identidad("codigo", GUARDADO, _transporte(**cambio))

    def test_respuesta_rara(self):
        with self.assertRaises(ErrorGoogle):
            google_ingreso.identidad("codigo", GUARDADO, lambda *a: (200, {"id_token": "basura"}))

    def test_pedido_solo_nombre_y_correo(self):
        url, guardar = google_ingreso.nuevo_pedido("http://testserver/ingresar/google/volver/")
        parametros = parse_qs(urlsplit(url).query)
        self.assertEqual(parametros["scope"], ["openid email profile"])
        self.assertEqual(parametros["nonce"], [guardar["unico"]])
        self.assertEqual(parametros["code_challenge_method"], ["S256"])


@override_settings(LEX_GOOGLE_CLIENT_ID=CLIENTE, LEX_GOOGLE_CLIENT_SECRET="s", LEX_REGISTRO_ABIERTO=True)
class IngresoConGoogleTests(TestCase):
    DATOS = {"sub": "1234567890", "email": "ana@gmail.test", "nombre": "Ana", "apellido": "Prueba"}

    def volver_de_google(self, siguiente="", datos=None):
        self.client.post("/ingresar/google/", {"next": siguiente})
        estado = self.client.session["google_ingreso"]["estado"]
        with mock.patch.object(google_ingreso, "identidad", return_value=datos or self.DATOS):
            return self.client.get("/ingresar/google/volver/", {"state": estado, "code": "c"})

    def test_va_a_google(self):
        respuesta = self.client.post("/ingresar/google/")
        self.assertTrue(respuesta["Location"].startswith("https://accounts.google.com/"))

    def test_estado_distinto_no_sirve(self):
        self.client.post("/ingresar/google/")
        with mock.patch.object(google_ingreso, "identidad") as identidad:
            self.client.get("/ingresar/google/volver/", {"state": "otro", "code": "c"})
        identidad.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cuenta_existente_con_ese_correo(self):
        ana = Usuario.objects.create_user("ana", email="Ana@gmail.test", password=CLAVE, correo_confirmado=True)
        respuesta = self.volver_de_google()
        self.assertRedirects(respuesta, "/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), ana.pk)
        ana.refresh_from_db()
        self.assertEqual(ana.google_sub, "1234567890")

    def test_con_doble_factor_pide_el_codigo(self):
        Usuario.objects.create_user("ana", email="ana@gmail.test", password=CLAVE, segundo_activo=True,
                                    correo_confirmado=True)
        respuesta = self.volver_de_google()
        self.assertRedirects(respuesta, "/ingresar/codigo/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dos_cuentas_con_el_mismo_correo(self):
        Usuario.objects.create_user("ana1", email="ana@gmail.test", password=CLAVE)
        Usuario.objects.create_user("ana2", email="ana@gmail.test", password=CLAVE)
        self.volver_de_google()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cuenta_desactivada(self):
        Usuario.objects.create_user("ana", email="ana@gmail.test", password=CLAVE, is_active=False,
                                    last_login="2026-01-01T00:00Z")
        self.volver_de_google()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cuenta_nueva_con_estudio(self):
        respuesta = self.volver_de_google()
        self.assertRedirects(respuesta, "/ingresar/google/cuenta-nueva/")
        self.assertContains(self.client.get("/ingresar/google/cuenta-nueva/"), "ana@gmail.test")
        # Sin aceptar los términos no se crea.
        self.client.post("/ingresar/google/cuenta-nueva/", {"estudio": "Estudio Ana", "tipo": "individual"})
        self.assertFalse(Usuario.objects.filter(email="ana@gmail.test").exists())
        respuesta = self.client.post("/ingresar/google/cuenta-nueva/", {
            "estudio": "Estudio Ana", "tipo": "individual", "acepto": "on",
        })
        self.assertRedirects(respuesta, "/", fetch_redirect_response=False)
        ana = Usuario.objects.get(email="ana@gmail.test")
        self.assertEqual((ana.username, ana.first_name, ana.google_sub), ("ana", "Ana", "1234567890"))
        self.assertFalse(ana.has_usable_password())
        estudio = Estudio.objects.get(nombre="Estudio Ana")
        self.assertEqual(Membresia.objects.get(estudio=estudio, usuario=ana).rol, "admin")
        # La segunda vez entra directo.
        self.client.logout()
        self.assertRedirects(self.volver_de_google(), "/", fetch_redirect_response=False)
        self.assertEqual(Usuario.objects.filter(email="ana@gmail.test").count(), 1)

    def test_usuario_repetido_suma_un_numero(self):
        Usuario.objects.create_user("ana", email="otra@correo.test", password=CLAVE)
        self.volver_de_google()
        self.client.post("/ingresar/google/cuenta-nueva/", {"estudio": "E", "tipo": "individual", "acepto": "on"})
        self.assertTrue(Usuario.objects.filter(username="ana2", email="ana@gmail.test").exists())

    def test_reemplaza_un_registro_sin_confirmar(self):
        with actual.ninguno():  # un registro a medias todavía no está en ningún estudio
            Usuario.objects.create_user("intruso", email="ana@gmail.test", password=CLAVE, is_active=False)
        self.volver_de_google()
        self.client.post("/ingresar/google/cuenta-nueva/", {"estudio": "E", "tipo": "individual", "acepto": "on"})
        self.assertFalse(Usuario.objects.filter(username="intruso").exists())
        self.assertTrue(Usuario.objects.filter(username="ana", is_active=True).exists())

    def test_desde_una_invitacion_no_crea_estudio(self):
        estudio = Estudio.objects.create(nombre="Estudio Uno")
        with actual.activar(estudio):
            inv = Invitacion.objects.create(email="ana@gmail.test", rol="abogado")
        destino = f"/invitacion/{inv.codigo}/"
        self.assertRedirects(self.volver_de_google(destino), "/ingresar/google/cuenta-nueva/")
        respuesta = self.client.post("/ingresar/google/cuenta-nueva/", {"acepto": "on"})
        self.assertRedirects(respuesta, destino, fetch_redirect_response=False)
        self.client.post(destino)
        ana = Usuario.objects.get(email="ana@gmail.test")
        self.assertEqual(list(ana.membresias.values_list("estudio__nombre", flat=True)), ["Estudio Uno"])

    @override_settings(LEX_REGISTRO_ABIERTO=False)
    def test_registro_cerrado_no_crea_cuentas(self):
        self.volver_de_google()
        self.assertNotIn("google_cuenta_nueva", self.client.session)

    def test_cuenta_con_ese_correo_sin_confirmar_no_se_entrega(self):
        # Alguien creó una cuenta con el correo de Ana (por ejemplo, desde una invitación).
        intruso = Usuario.objects.create_user("intruso", email="ana@gmail.test", password=CLAVE)
        self.volver_de_google()
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post("/ingresar/google/cuenta-nueva/", {"estudio": "E", "tipo": "individual", "acepto": "on"})
        ana = Usuario.objects.get(google_sub="1234567890")
        self.assertNotEqual(ana.pk, intruso.pk)
        intruso.refresh_from_db()
        self.assertIsNone(intruso.google_sub)

    def test_destino_de_afuera_no_se_sigue(self):
        Usuario.objects.create_user("ana", email="ana@gmail.test", password=CLAVE, correo_confirmado=True)
        respuesta = self.volver_de_google("https://otro.test/")
        self.assertRedirects(respuesta, "/", fetch_redirect_response=False)

    @override_settings(LEX_GOOGLE_CLIENT_ID="")
    def test_sin_configurar_no_existe(self):
        self.assertEqual(self.client.post("/ingresar/google/").status_code, 404)
        self.assertNotContains(self.client.get("/ingresar/"), "Continuar con Google")

    def test_la_pantalla_de_ingreso_ofrece_google(self):
        self.assertContains(self.client.get("/ingresar/"), "Continuar con Google")


@override_settings(LEX_GOOGLE_CLIENT_ID=CLIENTE, LEX_GOOGLE_CLIENT_SECRET="s")
class CuentaConGoogleTests(TestCase):
    def setUp(self):
        self.estudio = Estudio.objects.create(nombre="Estudio Uno")
        self.ana = Usuario.objects.create_user("ana", email="ana@gmail.test", password=None)
        self.ana.set_unusable_password()
        self.ana.google_sub = "1234567890"
        self.ana.save()
        Membresia.objects.create(estudio=self.estudio, usuario=self.ana, rol="abogado")
        self.client.force_login(self.ana)

    def test_sin_clave_no_confirma_acciones_delicadas(self):
        respuesta = self.client.post("/estudio/personas/", {"accion": "irse", "clave": "lo-que-sea"}, follow=True)
        self.assertContains(respuesta, "creala en Mi cuenta")

    def test_sin_clave_puede_activar_los_dos_pasos(self):
        respuesta = self.client.post("/cuenta/", {"accion": "empezar"})
        self.assertContains(respuesta, "Código de 6 números")

    @override_settings(LEX_DOBLE_FACTOR_ADMINS=True)
    def test_admin_sin_dos_pasos_ve_por_que(self):
        Membresia.objects.filter(usuario=self.ana).update(rol="admin")
        self.assertRedirects(self.client.get("/causas/"), "/cuenta/")
        self.assertContains(self.client.get("/cuenta/"), "Falta un paso para empezar a usar Foja")

    def test_crear_clave(self):
        self.assertContains(self.client.get("/cuenta/"), "Crear clave")
        self.client.post("/cuenta/", {"accion": "crear_clave", "new_password1": CLAVE, "new_password2": CLAVE})
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password(CLAVE))
        # Sigue con la sesión abierta.
        self.assertEqual(self.client.get("/cuenta/").status_code, 200)

    def test_no_desvincula_sin_clave(self):
        self.client.post("/cuenta/google/desvincular/")
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.google_sub, "1234567890")

    def test_desvincular_con_clave(self):
        Usuario.objects.filter(pk=self.ana.pk).update(password=make_password(CLAVE))
        self.client.force_login(Usuario.objects.get(pk=self.ana.pk))
        self.client.post("/cuenta/google/desvincular/")
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.google_sub)

    def test_vincular_una_google_de_otro_no_se_puede(self):
        Usuario.objects.filter(pk=self.ana.pk).update(google_sub=None)
        Usuario.objects.create_user("beto", email="beto@gmail.test", password=CLAVE, google_sub="999")
        self.client.post("/ingresar/google/")
        estado = self.client.session["google_ingreso"]["estado"]
        datos = {"sub": "999", "email": "beto@gmail.test", "nombre": "", "apellido": ""}
        with mock.patch.object(google_ingreso, "identidad", return_value=datos):
            self.client.get("/ingresar/google/volver/", {"state": estado, "code": "c"})
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.google_sub)

    def test_vincular(self):
        Usuario.objects.filter(pk=self.ana.pk).update(google_sub=None)
        self.client.force_login(Usuario.objects.get(pk=self.ana.pk))
        self.client.post("/ingresar/google/")
        estado = self.client.session["google_ingreso"]["estado"]
        datos = {"sub": "555", "email": "ana@gmail.test", "nombre": "", "apellido": ""}
        with mock.patch.object(google_ingreso, "identidad", return_value=datos):
            respuesta = self.client.get("/ingresar/google/volver/", {"state": estado, "code": "c"})
        self.assertRedirects(respuesta, "/cuenta/", fetch_redirect_response=False)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.google_sub, "555")
