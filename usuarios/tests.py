from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from auditoria.models import Cambio

from . import frenos
from .models import IntentoFallido, Usuario


class PermisosPorRolTests(TestCase):
    def crear(self, rol, **extra):
        return Usuario.objects.create_user(rol or "sinrol", password="clave-de-prueba", rol=rol, **extra)

    def estado(self, usuario, nombre):
        self.client.force_login(usuario)
        return self.client.get(reverse(f"admin:{nombre}")).status_code

    def test_el_panel_es_solo_de_soporte(self):
        # Sus listas no se filtran por estudio: ni un admin de estudio lo abre.
        for rol in Usuario.Rol.values:
            with self.subTest(rol=rol):
                self.assertEqual(self.estado(self.crear(rol, is_staff=True), "index"), 302)
        soporte = Usuario.objects.create_superuser("soporte", password="clave-de-prueba")
        self.assertEqual(self.estado(soporte, "index"), 200)

    def test_sin_rol_no_hay_permisos(self):
        usuario = self.crear("", is_staff=True)
        self.assertEqual(usuario.get_all_permissions(), set())
        self.assertEqual(self.estado(usuario, "expedientes_expediente_changelist"), 302)

    def test_usuario_inactivo_no_tiene_permisos(self):
        usuario = self.crear("abogado", is_active=False)
        self.assertFalse(usuario.has_perm("expedientes.view_expediente"))

    def test_solo_admin_del_estudio_borra_expedientes(self):
        usuario = self.crear("admin")
        self.assertTrue(usuario.has_perm("expedientes.delete_expediente"))
        self.assertTrue(usuario.has_perm("estudios.add_invitacion"))
        # El panel de Django (todas las cuentas) sigue siendo de la plataforma.
        self.assertEqual(self.estado(usuario, "usuarios_usuario_changelist"), 302)

    def test_nadie_con_rol_administra_usuarios_ni_borra_expedientes(self):
        for rol in set(Usuario.Rol.values) - {"admin"}:
            usuario = self.crear(rol)
            with self.subTest(rol=rol):
                self.assertEqual(self.estado(usuario, "usuarios_usuario_changelist"), 302)
                self.assertFalse(usuario.has_perm("expedientes.delete_expediente"))
                self.assertFalse(usuario.has_perm("personas.delete_persona"))

    def test_solo_abogado_carga_dias_inhabiles(self):
        esperado = {"abogado": 200, "procurador": 403, "administrativo": 403}
        for rol, codigo in esperado.items():
            with self.subTest(rol=rol):
                self.client.force_login(self.crear(rol))
                self.assertEqual(self.client.get(reverse("inhabil_nuevo")).status_code, codigo)

    def test_cambiar_el_rol_cambia_los_permisos(self):
        usuario = self.crear("abogado")
        self.assertTrue(usuario.has_perm("expedientes.delete_documento"))
        usuario.rol = "administrativo"
        usuario.save()
        recargado = Usuario.objects.get(pk=usuario.pk)
        self.assertFalse(recargado.has_perm("expedientes.delete_documento"))


class DireccionDeQuienEntraTests(SimpleTestCase):
    """En internet todos llegan por el intermediario: el freno usa la dirección que él agrega."""

    def equipo(self, reenviado=None):
        extra = {"HTTP_X_FORWARDED_FOR": reenviado} if reenviado is not None else {}
        return frenos._equipo(RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", **extra))

    def test_en_una_pc_usa_la_conexion(self):
        self.assertEqual(self.equipo("1.2.3.4"), "10.0.0.1")

    @override_settings(LEX_WEB=True, LEX_SALTOS_PROXY=1)
    def test_en_internet_usa_la_que_agrega_el_intermediario(self):
        self.assertEqual(self.equipo("1.2.3.4"), "1.2.3.4")
        # Lo que manda quien entra va adelante y no se toma en cuenta.
        self.assertEqual(self.equipo("6.6.6.6, 1.2.3.4"), "1.2.3.4")
        self.assertEqual(self.equipo(), "10.0.0.1")


class FrenoDeIntentosTests(TestCase):
    CLAVE = "clave-de-prueba"

    def setUp(self):
        Usuario.objects.create_user("abogada", password=self.CLAVE, rol="abogado")

    def intentar(self, clave="equivocada", usuario="abogada", equipo="192.168.0.10"):
        return self.client.post(
            reverse("login"), {"username": usuario, "password": clave}, REMOTE_ADDR=equipo,
        )

    def fallar(self, veces=frenos.MAXIMO, **datos):
        for _ in range(veces):
            self.intentar(**datos)

    def entra(self, **datos):
        self.intentar(self.CLAVE, **datos)
        return "_auth_user_id" in self.client.session

    def test_despues_de_varios_errores_ni_la_clave_correcta_entra(self):
        self.fallar()
        self.assertContains(self.intentar(self.CLAVE), "Demasiados intentos")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_antes_del_limite_entra_y_la_cuenta_vuelve_a_cero(self):
        self.fallar(frenos.MAXIMO - 1)
        self.assertTrue(self.entra())
        self.assertFalse(IntentoFallido.objects.exists())

    def test_cambiar_mayusculas_no_lo_esquiva(self):
        self.fallar(usuario="ABOGADA")
        self.assertFalse(self.entra())

    def test_otra_pc_no_queda_frenada(self):
        self.fallar()
        self.assertTrue(self.entra(equipo="192.168.0.11"))

    def test_probar_muchos_usuarios_frena_la_pc(self):
        for numero in range(frenos.MAXIMO_POR_PC):
            self.intentar(usuario=f"nadie{numero}")
        self.assertFalse(self.entra())

    def test_la_espera_termina_y_no_se_alarga_insistiendo(self):
        self.fallar(frenos.MAXIMO + 5)
        self.assertEqual(IntentoFallido.objects.count(), frenos.MAXIMO)
        IntentoFallido.objects.update(cuando=timezone.now() - frenos.ESPERA - timedelta(seconds=1))
        self.assertTrue(self.entra())

    def test_queda_anotado_una_vez_sin_copiar_nombres_inexistentes(self):
        self.fallar(frenos.MAXIMO + 3)
        self.fallar(usuario="esto-era-una-clave", equipo="192.168.0.12")
        textos = list(Cambio.todos.filter(accion="bloqueo").values_list("descripcion", flat=True))
        self.assertEqual(len(textos), 2)
        self.assertIn("usuario abogada, desde 192.168.0.10", " ".join(textos))
        self.assertNotIn("esto-era-una-clave", " ".join(textos))

    def test_el_panel_usa_el_mismo_ingreso(self):
        respuesta = self.client.get("/admin/login/?next=/admin/")
        self.assertRedirects(
            respuesta, f"{reverse('login')}?next=/admin/", fetch_redirect_response=False,
        )

    def test_desbloquear(self):
        self.fallar()
        call_command("desbloquear", "abogada", stdout=StringIO())
        self.assertTrue(self.entra())

    @override_settings(LEX_DEMO=True)
    def test_en_la_demo_no_se_frena(self):
        self.fallar()
        self.assertTrue(self.entra())
