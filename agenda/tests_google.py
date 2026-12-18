from datetime import time, timedelta
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from expedientes.models import Expediente
from usuarios.models import Usuario

from .google import cifrado, cliente, sync
from .google.cliente import ErrorGoogle
from .models import BorradoPendiente, ConexionGoogle, EnlaceGoogle, Evento


def dia(cantidad):
    return timezone.localdate() + timedelta(days=cantidad)


class CalendarioFalso:
    """Imita lo que el sistema usa de Google: etags, marcas de sincronización y borrados."""

    def __init__(self):
        self.eventos, self.cambios, self.reloj = {}, [], 0
        self.vencer_marca = False
        self.fallar = None

    def _tocar(self, identificador, datos):
        self.reloj += 1
        datos["etag"] = f'"{self.reloj}"'
        self.eventos[identificador] = datos
        self.cambios.append((self.reloj, identificador))
        return dict(datos)

    def crear_calendario(self, nombre):
        return "calendario-1"

    def listar(self, calendario, sync_token="", pagina=""):
        if self.fallar:
            raise self.fallar
        if sync_token and self.vencer_marca:
            self.vencer_marca = False
            raise ErrorGoogle("vencida", 410)
        desde = int(sync_token or 0)
        ids = dict.fromkeys(i for n, i in self.cambios if n > desde)
        return {"items": [dict(self.eventos[i]) for i in ids], "nextSyncToken": str(self.reloj)}

    def insertar(self, calendario, cuerpo):
        if cuerpo["id"] in self.eventos:
            raise ErrorGoogle("ya existe", 409)
        return self._tocar(cuerpo["id"], {**cuerpo, "status": "confirmed"})

    def modificar(self, calendario, identificador, cuerpo):
        actual = self.eventos.get(identificador)
        if actual is None or actual.get("status") == "cancelled":
            raise ErrorGoogle("no está", 404)
        limpio = {
            c: {k: v for k, v in x.items() if v is not None} if isinstance(x, dict) else x
            for c, x in cuerpo.items()
        }
        return self._tocar(identificador, {**actual, **limpio})

    def borrar(self, calendario, identificador):
        if identificador not in self.eventos:
            raise ErrorGoogle("no está", 404)
        self._tocar(identificador, {"id": identificador, "status": "cancelled"})

    # Lo que haría una persona en Google
    def crear_a_mano(self, identificador, titulo, fecha, **extra):
        return self._tocar(identificador, {
            "id": identificador, "status": "confirmed", "summary": titulo,
            "start": {"date": fecha.isoformat()}, **extra,
        })

    def editar_a_mano(self, identificador, **cambios):
        return self._tocar(identificador, {**self.eventos[identificador], **cambios})


class SyncTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.google = CalendarioFalso()
        self.con = sync.conectar("token-secreto", self.abogada, cliente=self.google)

    def conexion(self):
        return ConexionGoogle.objects.get(pk=self.con.pk)

    def evento(self, titulo="Contestar traslado", **extra):
        datos = {"tipo": "vencimiento", "fecha": dia(5), "responsable": self.abogada}
        return Evento.objects.create(titulo=titulo, **{**datos, **extra})

    def pasar(self, con=None, google=None):
        return sync.sincronizar(con or self.conexion(), cliente=google or self.google)

    def enlace(self, evento, con=None):
        return EnlaceGoogle.objects.get(conexion=con or self.con, evento=evento)

    def remoto(self, evento, con=None, google=None):
        return (google or self.google).eventos[self.enlace(evento, con).google_id]

    def subido(self, **extra):
        evento = self.evento(**extra)
        self.pasar()
        evento.refresh_from_db()
        return evento

    def mover_en_google(self, evento, fecha, **extra):
        self.google.editar_a_mano(self.enlace(evento).google_id, start={"date": fecha.isoformat()}, **extra)
        self.pasar()
        evento.refresh_from_db()

    def detalle(self, valor=True):
        ConexionGoogle.objects.filter(pk=self.con.pk).update(enviar_detalle=valor)

    def test_el_token_se_guarda_cifrado(self):
        guardado = self.conexion().token_cifrado
        self.assertNotIn("token-secreto", guardado)
        self.assertEqual(cifrado.descifrar(guardado), "token-secreto")

    def test_por_defecto_no_salen_nombres(self):
        causa = Expediente.objects.create(caratula="Pérez c/ Gómez", numero="LP-1", fuero="civil")
        evento = self.subido(titulo="Llamar a Pérez", expediente=causa, notas="reservado")
        remoto = self.remoto(evento)
        self.assertEqual(remoto["summary"], "Vencimiento · LP-1")
        for secreto in ("Pérez", "Gómez", "reservado"):
            self.assertNotIn(secreto, str(remoto))

    def test_con_detalle_viajan_titulo_y_caratula_pero_nunca_las_notas(self):
        causa = Expediente.objects.create(caratula="Pérez c/ Gómez", fuero="civil")
        evento = self.subido(expediente=causa, notas="reservado")
        self.detalle()
        self.pasar()
        remoto = self.remoto(evento)
        self.assertEqual(remoto["summary"], "Contestar traslado")
        self.assertIn("Pérez c/ Gómez", remoto["description"])
        self.assertNotIn("reservado", str(remoto))

    def test_repetir_la_pasada_no_manda_ni_duplica_nada(self):
        self.evento()
        self.assertEqual(self.pasar()["enviados"], 1)
        segunda = self.pasar()
        self.assertEqual((segunda["enviados"], segunda["nuevos"], segunda["a_revisar"]), (0, 0, 0))
        self.assertEqual((len(self.google.eventos), Evento.objects.count()), (1, 1))

    def test_dia_completo_y_con_hora(self):
        evento = self.subido()
        self.assertEqual(self.remoto(evento)["end"], {"date": dia(6).isoformat()})
        evento.hora = time(9, 30)
        evento.save()
        self.pasar()
        self.assertTrue(self.remoto(evento)["start"]["dateTime"].endswith("T09:30:00"))

    def test_editar_cumplir_y_borrar_se_repiten_en_google(self):
        evento = self.subido()
        evento.cumplido = True
        evento.save()
        self.pasar()
        self.assertTrue(self.remoto(evento)["summary"].startswith("✓ "))
        identificador = self.enlace(evento).google_id
        evento.delete()
        self.assertEqual(self.pasar()["borrados"], 1)
        self.assertEqual(self.google.eventos[identificador]["status"], "cancelled")
        self.assertFalse(BorradoPendiente.objects.exists())
        self.assertFalse(Evento.objects.exists())

    def test_lo_creado_en_google_entra_como_tarea_sin_causa(self):
        self.google.crear_a_mano("abc", "Reunión", dia(3))
        self.assertEqual(self.pasar()["nuevos"], 1)
        evento = Evento.objects.get()
        self.assertEqual(
            (evento.titulo, evento.tipo, evento.expediente, evento.responsable),
            ("Reunión", "tarea", None, self.abogada),
        )
        # Y sigue siendo editable en ambos sentidos aunque el modo sea sin nombres.
        self.google.editar_a_mano("abc", summary="Reunión movida")
        self.pasar()
        evento.refresh_from_db()
        self.assertEqual(evento.titulo, "Reunión movida")

    def test_no_importa_repetidos_ni_muy_viejos(self):
        self.google.crear_a_mano("rep", "Semanal", dia(1), recurrence=["RRULE:FREQ=WEEKLY"])
        self.google.crear_a_mano("viejo", "Viejo", dia(-90))
        self.assertEqual(self.pasar()["repetidos"], 1)
        self.assertFalse(Evento.objects.exists())

    def test_mover_una_tarea_en_google_se_aplica_solo(self):
        evento = self.subido(tipo="tarea")
        self.mover_en_google(evento, dia(9))
        self.assertEqual((evento.fecha, self.enlace(evento).propuesto), (dia(9), None))

    def test_mover_un_vencimiento_en_google_pide_confirmacion(self):
        evento = self.subido()
        self.mover_en_google(evento, dia(20))
        self.assertEqual(evento.fecha, dia(5))
        self.assertEqual(self.enlace(evento).propuesto["fecha"], dia(20).isoformat())
        # Mientras está pendiente no se pisa lo de Google.
        self.pasar()
        self.assertEqual(self.remoto(evento)["start"], {"date": dia(20).isoformat()})

    def test_decidir_a_favor_de_google_o_del_sistema(self):
        for usar_google, esperada in ((True, dia(20)), (False, dia(5))):
            with self.subTest(usar_google=usar_google):
                evento = self.subido()
                self.mover_en_google(evento, dia(20))
                sync.resolver(self.enlace(evento), usar_google)
                self.pasar()
                evento.refresh_from_db()
                self.assertEqual((evento.fecha, self.enlace(evento).propuesto), (esperada, None))
                self.assertEqual(self.remoto(evento)["start"]["date"], esperada.isoformat())

    def test_cambios_en_los_dos_lados_no_se_pisan(self):
        evento = self.subido(tipo="tarea")
        evento.fecha = dia(7)
        evento.save()
        self.mover_en_google(evento, dia(9))
        self.assertEqual(evento.fecha, dia(7))
        self.assertEqual(self.enlace(evento).propuesto["fecha"], dia(9).isoformat())

    def test_un_cambio_ajeno_en_google_no_deshace_la_edicion_local(self):
        evento = self.subido(tipo="tarea")
        evento.fecha = dia(7)
        evento.save()
        self.google.editar_a_mano(self.enlace(evento).google_id, attendees=[{"email": "a@example.com"}])
        self.pasar()
        self.assertIsNone(self.enlace(evento).propuesto)
        remoto = self.remoto(evento)
        self.assertEqual(remoto["start"]["date"], dia(7).isoformat())
        self.assertIn("attendees", remoto)

    def test_borrar_en_google_no_borra_en_el_sistema(self):
        evento = self.subido()
        identificador = self.enlace(evento).google_id
        self.google.borrar("c", identificador)
        self.pasar()
        self.assertTrue(self.enlace(evento).borrado)
        self.pasar()
        self.assertEqual(self.google.eventos[identificador]["status"], "cancelled")

    def test_mantener_un_borrado_lo_vuelve_a_crear(self):
        evento = self.subido()
        anterior = self.enlace(evento).google_id
        self.google.borrar("c", anterior)
        self.pasar()
        sync.resolver(self.enlace(evento), usar_google=False)
        self.pasar()
        self.assertNotEqual(self.remoto(evento)["id"], anterior)
        self.assertEqual(self.remoto(evento)["status"], "confirmed")

    def test_confirmar_un_borrado_borra_en_el_sistema(self):
        evento = self.subido()
        self.google.borrar("c", self.enlace(evento).google_id)
        self.pasar()
        sync.resolver(self.enlace(evento), usar_google=True)
        self.assertFalse(Evento.objects.exists())
        self.assertFalse(BorradoPendiente.objects.exists())

    def test_si_se_corta_despues_de_crear_no_duplica(self):
        evento = self.subido()
        EnlaceGoogle.objects.filter(evento=evento).update(etag="", huella="", ultimo=None)
        ConexionGoogle.objects.update(sync_token=str(self.google.reloj))
        self.pasar()
        self.assertEqual(len(self.google.eventos), 1)

    def test_marca_vencida_relee_todo_sin_duplicar(self):
        self.subido()
        self.google.crear_a_mano("abc", "Reunión", dia(3))
        self.google.vencer_marca = True
        self.pasar()
        self.pasar()
        self.assertEqual(Evento.objects.count(), 2)

    def test_un_error_queda_anotado_y_libera_el_bloqueo(self):
        self.google.fallar = ErrorGoogle("x", 400, "invalid_grant")
        with self.assertRaises(ErrorGoogle):
            self.pasar()
        con = self.conexion()
        self.assertIn("volver a conectar", con.ultimo_error)
        self.assertIsNone(con.en_curso_desde)
        self.google.fallar = None
        self.assertIsNotNone(self.pasar())
        self.assertEqual(self.conexion().ultimo_error, "")

    def test_no_corre_dos_veces_a_la_vez_ni_desconectada(self):
        ConexionGoogle.objects.update(en_curso_desde=timezone.now())
        self.assertIsNone(self.pasar())
        ConexionGoogle.objects.update(en_curso_desde=None)
        sync.desconectar(self.conexion())
        self.assertIsNone(self.pasar())

    def test_reconectar_la_misma_cuenta_conserva_los_enlaces(self):
        evento = self.subido()
        sync.desconectar(self.conexion())
        sync.conectar("otro-token", self.abogada, cliente=self.google)
        self.pasar()
        self.assertEqual(len(self.google.eventos), 1)
        self.assertTrue(self.enlace(evento).google_id)

    # --- Una conexión por persona ---

    def test_solo_lo_suyo_y_si_cambia_de_responsable_sale_de_su_google(self):
        procurador = Usuario.objects.create_user("procurador", password="x", rol="procurador")
        ajeno = self.evento(titulo="De otro", responsable=procurador)
        propio = self.subido()
        self.assertFalse(EnlaceGoogle.objects.filter(evento=ajeno).exists())
        identificador = self.enlace(propio).google_id
        propio.responsable = procurador
        propio.save()
        self.assertEqual(self.pasar()["borrados"], 1)
        self.assertEqual(self.google.eventos[identificador]["status"], "cancelled")
        self.assertFalse(EnlaceGoogle.objects.exists())

    def test_dos_personas_con_todo_el_estudio_ven_los_cambios_de_la_otra(self):
        socia = Usuario.objects.create_user("socia", password="x", rol="admin")
        google_socia = CalendarioFalso()
        con_socia = sync.conectar("token-socia", socia, cliente=google_socia)
        ConexionGoogle.objects.update(alcance=ConexionGoogle.Alcance.TODO)
        evento = self.evento(tipo="tarea")
        self.pasar()
        self.pasar(con_socia, google_socia)
        # La abogada mueve la tarea en su Google: llega al sistema y al Google de la socia.
        self.mover_en_google(evento, dia(9))
        self.pasar(ConexionGoogle.objects.get(pk=con_socia.pk), google_socia)
        self.assertEqual(self.remoto(evento, con_socia, google_socia)["start"]["date"], dia(9).isoformat())
        # Borrarlo en el sistema lo borra en los dos calendarios.
        ids = [self.enlace(evento).google_id, self.enlace(evento, con_socia).google_id]
        evento.delete()
        self.pasar()
        self.pasar(ConexionGoogle.objects.get(pk=con_socia.pk), google_socia)
        self.assertEqual(self.google.eventos[ids[0]]["status"], "cancelled")
        self.assertEqual(google_socia.eventos[ids[1]]["status"], "cancelled")

    def test_lo_creado_en_el_google_de_cada_una_queda_a_su_cargo(self):
        socia = Usuario.objects.create_user("socia", password="x", rol="admin")
        google_socia = CalendarioFalso()
        con_socia = sync.conectar("token-socia", socia, cliente=google_socia)
        google_socia.crear_a_mano("s1", "Reunión de socias", dia(2))
        self.pasar(con_socia, google_socia)
        self.assertEqual(Evento.objects.get().responsable, socia)
        self.pasar()  # la abogada solo copia lo suyo: no le llega
        self.assertEqual(len(self.google.eventos), 0)


@override_settings(LEX_GOOGLE_CLIENT_ID="id", LEX_GOOGLE_CLIENT_SECRET="secreto")
class ClienteTests(TestCase):
    def test_el_pedido_de_permiso_usa_pkce_y_el_permiso_minimo(self):
        url, estado, verificador = cliente.nuevo_pedido_de_permiso("http://127.0.0.1:8000/google/volver/")
        parametros = parse_qs(urlsplit(url).query)
        self.assertEqual(parametros["scope"], [cliente.ALCANCE])
        self.assertEqual(parametros["code_challenge_method"], ["S256"])
        self.assertEqual(parametros["state"], [estado])
        self.assertNotIn(verificador, url)
        self.assertGreaterEqual(len(verificador), 43)

    def test_sin_el_permiso_de_calendario_no_se_conecta(self):
        def transporte(*args):
            return 200, {"scope": "otro", "refresh_token": "x"}

        with self.assertRaises(ErrorGoogle):
            cliente.canjear_codigo("c", "v", "r", transporte)

    def test_renueva_el_acceso_una_sola_vez(self):
        pedidos = []

        def transporte(metodo, url, cabeceras, cuerpo):
            pedidos.append(url)
            if url == cliente.URL_TOKEN:
                return 200, {"access_token": "a"}
            return 200, {"items": []}

        c = cliente.Cliente("t", transporte)
        c.listar("cal@group", "marca")
        c.listar("cal@group")
        self.assertEqual(pedidos.count(cliente.URL_TOKEN), 1)
        self.assertIn("cal%40group", pedidos[1])
        self.assertIn("syncToken=marca", pedidos[1])


@override_settings(LEX_GOOGLE_CLIENT_ID="id", LEX_GOOGLE_CLIENT_SECRET="secreto")
class PantallaGoogleTests(TestCase):
    def entrar(self, rol):
        usuario = Usuario.objects.create_user(rol, password="x", rol=rol)
        self.client.force_login(usuario)
        return usuario

    def para_revisar(self, usuario, titulo="Para revisar"):
        evento = Evento.objects.create(tipo="tarea", titulo=titulo, fecha=dia(1), responsable=usuario)
        con = ConexionGoogle.objects.create(usuario=usuario, token_cifrado="x", calendario_id="c")
        EnlaceGoogle.objects.create(conexion=con, evento=evento, google_id="g", borrado=True)
        return evento

    def test_en_la_web_cada_persona_conecta_la_suya(self):
        self.entrar("procurador")
        respuesta = self.client.post(reverse("google_conectar"))
        self.assertTrue(respuesta["Location"].startswith(cliente.URL_AUTORIZAR))

    @override_settings(LEX_INSTALADO=True)
    def test_en_la_pc_del_estudio_solo_desde_la_pc_servidor(self):
        url = reverse("google_conectar")
        self.entrar("abogado")
        with self.settings(ALLOWED_HOSTS=["192.168.0.10", "127.0.0.1"]):
            desde_red = self.client.post(url, HTTP_HOST="192.168.0.10")
            self.assertEqual(desde_red["Location"], reverse("google"))
            local = self.client.post(url, HTTP_HOST="127.0.0.1")
            self.assertTrue(local["Location"].startswith(cliente.URL_AUTORIZAR))

    def test_rechaza_una_vuelta_que_no_pedimos(self):
        usuario = self.entrar("abogado")
        respuesta = self.client.get(reverse("google_volver"), {"code": "x", "state": "falso"})
        self.assertRedirects(respuesta, reverse("google"))
        self.assertFalse(ConexionGoogle.objects.filter(usuario=usuario).exists())

    def test_si_cambia_de_estudio_mientras_autoriza_no_se_guarda_en_el_otro(self):
        from unittest import mock

        from estudios.middleware import CLAVE_SESION
        from estudios.models import Estudio, Membresia

        usuario = self.entrar("abogado")
        otro = Estudio.objects.create(nombre="Otro estudio")
        Membresia.objects.create(estudio=otro, usuario=usuario, rol="abogado")
        self.client.post(reverse("google_conectar"))
        estado = self.client.session["google_oauth"][0]
        sesion = self.client.session
        sesion[CLAVE_SESION] = otro.pk
        sesion.save()
        with mock.patch.object(cliente, "canjear_codigo", return_value="refresco") as canje:
            self.client.get(reverse("google_volver"), {"state": estado, "code": "c"})
        canje.assert_not_called()
        self.assertFalse(ConexionGoogle.todos.filter(usuario=usuario).exclude(token_cifrado="").exists())

    def test_las_pantallas_cargan_con_cosas_para_revisar(self):
        self.para_revisar(self.entrar("abogado"))
        for nombre in ("google", "inicio"):
            self.assertContains(self.client.get(reverse(nombre)), "Se borró en tu Google")

    def test_lo_para_revisar_de_otra_persona_no_se_ve_ni_se_toca(self):
        otra = Usuario.objects.create_user("otra", password="x", rol="abogado")
        evento = self.para_revisar(otra, "Revisión ajena")
        self.entrar("abogado")
        self.assertNotContains(self.client.get(reverse("google")), "Revisión ajena")
        url = reverse("google_revisar", args=[evento.pk])
        self.assertEqual(self.client.post(url, {"usar": "sistema"}).status_code, 404)

    def test_borrar_desde_la_revision_exige_permiso_de_borrar(self):
        evento = self.para_revisar(self.entrar("procurador"))
        url = reverse("google_revisar", args=[evento.pk])
        self.assertEqual(self.client.post(url, {"usar": "google"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"usar": "sistema"}).status_code, 302)
        self.assertFalse(EnlaceGoogle.objects.exists())  # se vuelve a crear en la próxima pasada

    @override_settings(LEX_DEMO=True)
    def test_la_demo_no_se_conecta(self):
        self.entrar("abogado")
        self.assertEqual(self.client.get(reverse("google")).status_code, 403)
        self.assertEqual(self.client.post(reverse("google_conectar")).status_code, 403)
