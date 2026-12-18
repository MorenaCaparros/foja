import json
from datetime import datetime, time, timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from agenda.models import Evento
from estudios import actual
from estudios.models import Estudio, Membresia
from expedientes.models import Expediente
from usuarios.models import Usuario

from . import envio
from .models import Preferencia, Suscripcion

CLAVES = {"LEX_VAPID_PUBLICA": "publica", "LEX_VAPID_PRIVADA": "privada", "LEX_TAREAS_CLAVE": "clave-tarea"}
FCM = "https://fcm.googleapis.com/fcm/send/abc"


class Respuesta:
    def __init__(self, estado):
        self.status_code = estado


@override_settings(**CLAVES)
class EnvioTests(TestCase):
    def setUp(self):
        self.estudio = Estudio.objects.create(nombre="Estudio Uno", tipo="equipo")
        with actual.activar(self.estudio):
            self.ana = Usuario.objects.create_user("ana", password="x", rol="abogado")
            self.beto = Usuario.objects.create_user("beto", password="x", rol="procurador")
            self.causa = Expediente.objects.create(
                caratula="Pérez, Juan c/ Secreta S.A. s/ despido", fuero="laboral", numero="123/2026",
            )
        self.equipo = Suscripcion.objects.create(usuario=self.ana, endpoint=FCM, p256dh="k", auth="a")
        self.hoy = timezone.localdate()
        self.ahora = timezone.make_aware(datetime.combine(self.hoy, time(9)))
        parche = mock.patch("pywebpush.webpush")
        self.webpush = parche.start()
        self.addCleanup(parche.stop)

    def evento(self, dias=1, **datos):
        with actual.activar(self.estudio):
            return Evento.objects.create(**{
                "tipo": "vencimiento", "titulo": "Llamar a Juan Pérez", "fecha": self.hoy + timedelta(days=dias),
                "responsable": self.ana, "expediente": self.causa, **datos,
            })

    def mandados(self):
        return [json.loads(c.kwargs["data"]) for c in self.webpush.call_args_list]

    def test_el_aviso_no_dice_caratula_ni_titulo(self):
        self.evento(hora=time(10, 30))
        self.assertEqual(envio.mandar(self.ahora), 1)
        aviso = self.mandados()[0]
        self.assertEqual(aviso["titulo"], "Mañana en Foja")
        self.assertEqual(aviso["cuerpo"], "Vencimiento a las 10:30 en la causa 123/2026")
        crudo = json.dumps(aviso, ensure_ascii=False)
        for secreto in ("Pérez", "Secreta", "Llamar", "Juan"):
            self.assertNotIn(secreto, crudo)

    def test_no_repite_y_vuelve_a_avisar_si_cambia_la_fecha(self):
        evento = self.evento()
        envio.mandar(self.ahora)
        envio.mandar(self.ahora)
        self.assertEqual(self.webpush.call_count, 1)
        with actual.activar(self.estudio):
            Evento.objects.filter(pk=evento.pk).update(fecha=self.hoy)  # se adelantó a hoy
        envio.mandar(self.ahora)
        self.assertEqual(self.webpush.call_count, 2)

    def test_si_no_llego_se_reintenta(self):
        from pywebpush import WebPushException

        self.evento()
        self.webpush.side_effect = WebPushException("caído", response=Respuesta(503))
        self.assertEqual(envio.mandar(self.ahora), 0)
        self.webpush.side_effect = None
        self.assertEqual(envio.mandar(self.ahora), 1)

    def test_equipo_que_ya_no_existe_se_borra(self):
        from pywebpush import WebPushException

        self.evento()
        self.webpush.side_effect = WebPushException("no existe", response=Respuesta(410))
        envio.mandar(self.ahora)
        self.assertFalse(Suscripcion.objects.exists())

    def test_respeta_hora_y_anticipacion(self):
        self.evento(dias=3)
        Preferencia.objects.create(usuario=self.ana, dias_antes="3", hora=10)
        self.assertEqual(envio.mandar(self.ahora), 0)  # son las 9
        self.assertEqual(envio.mandar(self.ahora + timedelta(hours=1)), 1)
        self.assertEqual(self.mandados()[0]["titulo"], "En 3 días en Foja")

    def test_solo_lo_suyo_salvo_que_pida_todo_el_estudio(self):
        self.evento(responsable=self.beto)
        self.assertEqual(envio.mandar(self.ahora), 0)
        Preferencia.objects.create(usuario=self.ana, todo_el_estudio=True)
        self.assertEqual(envio.mandar(self.ahora), 1)

    def test_varios_juntos_en_un_solo_aviso(self):
        self.evento()
        self.evento(tipo="audiencia")
        self.evento(expediente=None)
        envio.mandar(self.ahora)
        self.assertEqual(self.mandados()[0]["cuerpo"], "1 audiencia, 2 vencimientos")

    def test_nunca_mezcla_estudios_y_nombra_el_estudio_si_hay_varios(self):
        otro = Estudio.objects.create(nombre="Estudio Propio")
        Membresia.objects.create(estudio=otro, usuario=self.ana, rol="admin")
        with actual.activar(otro):
            Evento.objects.create(tipo="tarea", titulo="t", fecha=self.hoy + timedelta(days=1),
                                  responsable=self.ana)
        self.evento()
        envio.mandar(self.ahora)
        titulos = sorted(a["titulo"] for a in self.mandados())
        self.assertEqual(titulos, ["Mañana en Foja · Estudio Propio", "Mañana en Foja · Estudio Uno"])
        cuerpos = {a["titulo"]: a["cuerpo"] for a in self.mandados()}
        self.assertEqual(cuerpos["Mañana en Foja · Estudio Propio"], "Tarea")

    def test_quien_dejo_el_estudio_no_recibe_avisos_de_ahi(self):
        self.evento()
        Membresia.objects.filter(usuario=self.ana).update(activa=False)
        self.assertEqual(envio.mandar(self.ahora), 0)


class ServicioTests(TestCase):
    def test_solo_servicios_de_avisos_conocidos(self):
        for bueno in (FCM, "https://updates.push.services.mozilla.com/wpush/v2/x",
                      "https://web.push.apple.com/abc", "https://db5p.notify.windows.com/w/?token=x"):
            self.assertTrue(envio.servicio_valido(bueno), bueno)
        for malo in ("http://fcm.googleapis.com/x", "https://fcm.googleapis.com.malo.test/x",
                     "https://malo.test/fcm.googleapis.com", "https://127.0.0.1/x", "", "javascript:alert(1)"):
            self.assertFalse(envio.servicio_valido(malo), malo)


@override_settings(**CLAVES)
class PantallasTests(TestCase):
    def setUp(self):
        self.ana = Usuario.objects.create_user("ana", password="x", rol="abogado")
        self.client.force_login(self.ana)

    def suscribir(self, endpoint=FCM, cliente=None):
        return (cliente or self.client).post(
            "/cuenta/avisos/suscribir/", json.dumps({"endpoint": endpoint, "keys": {"p256dh": "k", "auth": "a"}}),
            content_type="application/json",
        )

    def test_suscribir_y_rechazar_direcciones_raras(self):
        self.assertEqual(self.suscribir().status_code, 200)
        self.assertEqual(self.suscribir("https://malo.test/x").status_code, 400)
        self.assertEqual(list(Suscripcion.objects.values_list("endpoint", flat=True)), [FCM])

    def test_el_mismo_celular_con_otra_cuenta_pasa_a_esa_cuenta(self):
        self.suscribir()
        beto = Usuario.objects.create_user("beto", password="x", rol="procurador")
        otro = self.client_class()
        otro.force_login(beto)
        self.suscribir(cliente=otro)
        self.assertEqual(Suscripcion.objects.get().usuario, beto)

    def test_preferencias(self):
        self.client.post("/cuenta/avisos/", {"anticipacion": ["1", "3"], "hora": "7"})
        preferencia = Preferencia.objects.get(usuario=self.ana)
        self.assertEqual((preferencia.dias(), preferencia.hora), ([1, 3], 7))

    def test_la_tarea_exige_la_clave(self):
        anonimo = self.client_class()
        self.assertEqual(anonimo.post("/tareas/avisos/").status_code, 404)
        self.assertEqual(anonimo.post("/tareas/avisos/", HTTP_AUTHORIZATION="Bearer otra").status_code, 404)
        with mock.patch("notificaciones.envio.mandar", return_value=2):
            respuesta = anonimo.post("/tareas/avisos/", HTTP_AUTHORIZATION="Bearer clave-tarea")
        self.assertEqual(respuesta.json(), {"avisos": 2})

    @override_settings(LEX_TAREAS_CLAVE="")
    def test_sin_clave_configurada_la_tarea_no_existe(self):
        respuesta = self.client_class().post("/tareas/avisos/", HTTP_AUTHORIZATION="Bearer ")
        self.assertEqual(respuesta.status_code, 404)

    def test_service_worker_en_la_raiz(self):
        respuesta = self.client_class().get("/sw.js")
        self.assertEqual(respuesta["Content-Type"], "application/javascript")
        self.assertContains(respuesta, "showNotification")
