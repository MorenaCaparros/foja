from datetime import date
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase
from django.urls import reverse

from agenda.models import DiaInhabil, Evento
from auditoria.models import Cambio
from expedientes.models import Expediente
from usuarios.models import Usuario

from . import calculo
from .models import Plazo

PBA = calculo.JURISDICCION


def inhabil(desde, hasta=None, tipo="feriado", motivo="Feriado de prueba", **extra):
    return DiaInhabil.objects.create(
        tipo=tipo, desde=desde, hasta=hasta or desde, motivo=motivo, **extra,
    )


def calendario_completo(anio=2026):
    """Un feriado y las dos ferias, para que no avise que falta cargar el año."""
    inhabil(date(anio, 12, 25), motivo="Navidad")
    inhabil(date(anio, 1, 1), date(anio, 1, 31), "feria", "Feria de enero")
    inhabil(date(anio, 7, 20), date(anio, 7, 31), "feria", "Feria de invierno")


class NotificacionTests(TestCase):
    def notificar(self, tipo, fecha, departamento=""):
        return calculo.notificacion(tipo, fecha, calculo.Calendario(departamento))[0]

    def test_electronica_es_el_martes_o_viernes_siguiente(self):
        # 30/11/2026 es lunes.
        self.assertEqual(self.notificar("electronica", date(2026, 11, 30)), date(2026, 12, 1))
        # El mismo martes no vale: pasa al viernes.
        self.assertEqual(self.notificar("electronica", date(2026, 12, 1)), date(2026, 12, 4))
        self.assertEqual(self.notificar("electronica", date(2026, 12, 4)), date(2026, 12, 8))
        self.assertEqual(self.notificar("nota", date(2026, 12, 5)), date(2026, 12, 8))

    def test_si_el_dia_de_nota_es_inhabil_pasa_al_siguiente_habil(self):
        inhabil(date(2026, 12, 4))
        self.assertEqual(self.notificar("electronica", date(2026, 12, 1)), date(2026, 12, 7))

    def test_urgente_cedula_y_directa_son_ese_dia(self):
        for tipo in ("urgente", "cedula", "directa"):
            self.assertEqual(self.notificar(tipo, date(2026, 12, 2)), date(2026, 12, 2))

    def test_avisa_si_la_cedula_se_carga_en_dia_inhabil(self):
        _, _, avisos = calculo.notificacion("cedula", date(2026, 12, 5), calculo.Calendario())
        self.assertIn("no es un día hábil", avisos[0])


class VencimientoTests(TestCase):
    def setUp(self):
        calendario_completo()

    def calcular(self, fecha, dias, departamento="", **extra):
        return calculo.vencimiento(fecha, dias, calculo.Calendario(departamento), **extra)

    def test_cuenta_desde_el_dia_siguiente_y_solo_habiles(self):
        resultado = self.calcular(date(2026, 3, 5), 5)  # jueves
        self.assertEqual(resultado.empieza, date(2026, 3, 6))
        self.assertEqual(resultado.vence, date(2026, 3, 12))
        self.assertEqual(resultado.gracia, date(2026, 3, 13))
        self.assertEqual(resultado.avisos, [])

    def test_electronica_completa(self):
        inhabil(date(2026, 12, 7), tipo="asueto")
        inhabil(date(2026, 12, 8), motivo="Inmaculada")
        resultado = self.calcular(date(2026, 11, 30), 5, tipo="electronica")
        self.assertEqual(resultado.notificada, date(2026, 12, 1))
        self.assertEqual(resultado.vence, date(2026, 12, 10))

    def test_la_feria_no_cuenta(self):
        resultado = self.calcular(date(2026, 7, 16), 3)  # jueves antes de la feria
        self.assertEqual(resultado.vence, date(2026, 8, 4))

    def test_gracia_saltea_inhabiles(self):
        resultado = self.calcular(date(2026, 3, 6), 5)  # vence el viernes 13
        self.assertEqual(resultado.vence, date(2026, 3, 13))
        self.assertEqual(resultado.gracia, date(2026, 3, 16))

    def test_un_inhabil_sin_confirmar_se_cuenta_y_avisa(self):
        inhabil(date(2026, 3, 9), motivo="Asueto dudoso", a_confirmar=True)
        resultado = self.calcular(date(2026, 3, 5), 5)
        self.assertEqual(resultado.vence, date(2026, 3, 12))
        self.assertIn("Asueto dudoso", " ".join(resultado.avisos))

    def test_asueto_local_solo_en_su_departamento(self):
        inhabil(
            date(2026, 3, 9), tipo="asueto", motivo="Aniversario",
            jurisdiccion=PBA, departamento_judicial="Junín",
        )
        self.assertEqual(self.calcular(date(2026, 3, 5), 5, "junin").vence, date(2026, 3, 13))
        otro = self.calcular(date(2026, 3, 5), 5, "La Plata")
        self.assertEqual(otro.vence, date(2026, 3, 12))
        self.assertIn("Junín", " ".join(self.calcular(date(2026, 3, 5), 5).avisos))

    def test_ignora_inhabiles_de_otra_jurisdiccion(self):
        inhabil(date(2026, 3, 9), jurisdiccion="Nación")
        self.assertEqual(self.calcular(date(2026, 3, 5), 5).vence, date(2026, 3, 12))

    def test_ampliacion_por_distancia(self):
        for kilometros, dias in ((0, 0), (99, 0), (100, 1), (200, 1), (299, 1), (300, 2), (410, 2)):
            self.assertEqual(calculo.dias_por_distancia(kilometros), dias, kilometros)
        resultado = self.calcular(date(2026, 3, 5), 5, kilometros=300)
        self.assertEqual((resultado.total, resultado.vence), (7, date(2026, 3, 16)))

    def test_dias_corridos(self):
        resultado = self.calcular(date(2026, 3, 5), 10, unidad=calculo.CORRIDOS, kilometros=500)
        self.assertEqual(resultado.vence, date(2026, 3, 15))  # domingo
        self.assertIsNone(resultado.gracia)
        self.assertEqual(resultado.distancia, 0)
        self.assertIn("inhábil", " ".join(resultado.avisos))

    def test_avisa_si_falta_cargar_el_anio_siguiente(self):
        avisos = " ".join(self.calcular(date(2026, 12, 30), 25).avisos)
        self.assertIn("No hay feriados cargados para 2027", avisos)
        self.assertIn("No hay feria cargada para enero de 2027", avisos)

    def test_el_detalle_llega_del_comienzo_al_dia_de_gracia(self):
        resultado = self.calcular(date(2026, 3, 6), 5, tipo="electronica")
        fechas = [d.fecha for d in resultado.detalle]
        self.assertEqual(fechas, sorted(set(fechas)))
        self.assertEqual((fechas[0], fechas[-1]), (date(2026, 3, 6), resultado.gracia))
        self.assertEqual((fechas[-1] - fechas[0]).days + 1, len(fechas))
        self.assertEqual(sum(d.clase in ("contado", "vence") for d in resultado.detalle), 5)
        meses = calculo.meses(resultado.detalle)
        self.assertEqual([m["titulo"] for m in meses], ["Marzo 2026"])
        self.assertTrue(all(len(s) == 7 for s in meses[0]["semanas"]))

    def test_hacia_atras(self):
        fecha, detalle, avisos = calculo.hacia_atras(date(2026, 3, 10), 2, calculo.Calendario())
        self.assertEqual(fecha, date(2026, 3, 6))
        self.assertEqual((detalle[0].fecha, detalle[0].clase), (fecha, "vence"))
        self.assertEqual(avisos, [])

    def test_entre_dos_fechas(self):
        inhabil(date(2026, 3, 9), motivo="Asueto")
        cuenta = calculo.entre(date(2026, 3, 5), date(2026, 3, 12), calculo.Calendario())
        self.assertEqual(
            (cuenta["habiles"], cuenta["corridos"], cuenta["fines"], cuenta["motivos"]),
            (4, 7, 2, {"Asueto": 1}),
        )


class PantallaTests(TestCase):
    def setUp(self):
        calendario_completo()
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.administrativa = Usuario.objects.create_user(
            "admin1", password="x", rol="administrativo",
        )
        self.causa = Expediente.objects.create(
            caratula="Causa inventada", fuero="civil", departamento_judicial="Junín",
        )
        self.plazo = Plazo.objects.get(fuero="civil", nombre="Apelar")
        self.client.force_login(self.abogada)

    def pedir(self, **datos):
        return self.client.get(reverse("plazos"), datos)

    def datos(self, **extra):
        return {
            "modo": "vencimiento", "notificacion": "directa", "fecha": "2026-03-05",
            "plazo": self.plazo.pk, "dias": "", **extra,
        }

    def test_vienen_plazos_cargados_y_sin_validar(self):
        self.assertGreater(Plazo.objects.filter(fuero="civil").count(), 20)
        self.assertGreater(Plazo.objects.filter(fuero="laboral").count(), 10)
        self.assertFalse(Plazo.objects.exclude(validado_el=None).exists())

    def test_abre_vacia_sin_errores(self):
        respuesta = self.pedir(causa=self.causa.pk)
        self.assertContains(respuesta, "Junín")
        self.assertNotContains(respuesta, "con-error")

    def test_calcula_con_un_plazo_frecuente(self):
        respuesta = self.pedir(**self.datos())
        self.assertEqual(respuesta.context["resultado"].vence, date(2026, 3, 12))
        self.assertContains(respuesta, "no fue validado")
        self.assertContains(respuesta, "CPCC art. 244")

    def test_avisa_si_se_cambian_los_dias_del_plazo(self):
        respuesta = self.pedir(**self.datos(dias="3"))
        self.assertEqual(respuesta.context["resultado"].vence, date(2026, 3, 10))
        self.assertContains(respuesta, "figura con 5")

    def test_pide_dias_o_plazo_y_rechaza_fechas_absurdas(self):
        respuesta = self.pedir(**self.datos(plazo=""))
        self.assertContains(respuesta, "Escribí los días")
        self.assertContains(self.pedir(**self.datos(fecha="9999-12-30")), "Revisá el año")
        respuesta = self.pedir(modo="entre", desde="2026-03-05", hasta="2026-03-05")
        self.assertContains(respuesta, "posterior")

    def test_los_otros_modos(self):
        atras = self.pedir(modo="atras", fecha="2026-03-10", dias="2")
        self.assertEqual(atras.context["atras"], date(2026, 3, 6))
        entre = self.pedir(modo="entre", desde="2026-03-05", hasta="2026-03-12")
        self.assertEqual(entre.context["cuenta"]["habiles"], 5)
        self.assertEqual(self.pedir(modo="cualquiera").context["modo"], "vencimiento")

    def test_agendar_en_la_causa_queda_cargado(self):
        respuesta = self.pedir(**self.datos(causa=self.causa.pk))
        enlace = respuesta.context["agendar"]
        self.assertEqual(urlsplit(enlace).path, reverse("evento_nuevo", args=[self.causa.pk]))
        alta = self.client.get(enlace)
        inicial = alta.context["form"].initial
        self.assertEqual(inicial["fecha"], date(2026, 3, 12))
        self.assertEqual(inicial["titulo"], "Vence: Apelar")
        self.assertIn("Calculado por el sistema", inicial["notas"])
        self.assertEqual(inicial["expediente"], self.causa.pk)
        notas = parse_qs(urlsplit(enlace).query)["notas"][0]
        self.client.post(enlace, {
            "tipo": "vencimiento", "titulo": inicial["titulo"], "fecha": "2026-03-12",
            "responsable": self.abogada.pk, "expediente": self.causa.pk, "notas": notas,
        })
        self.assertEqual(Evento.objects.get().fecha, date(2026, 3, 12))

    def test_permisos(self):
        self.client.force_login(self.administrativa)
        self.assertEqual(self.pedir(**self.datos()).status_code, 200)
        self.assertEqual(self.client.get(reverse("plazo_nuevo")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("plazo_validar", args=[self.plazo.pk])).status_code, 403,
        )
        self.client.logout()
        self.assertEqual(self.pedir().status_code, 302)

    def test_validar_y_volver_a_validar_si_cambia(self):
        self.client.post(reverse("plazo_validar", args=[self.plazo.pk]))
        self.plazo.refresh_from_db()
        self.assertEqual(self.plazo.validado_por, self.abogada)
        self.assertNotContains(self.pedir(**self.datos()), "no fue validado")
        self.client.post(reverse("plazo_editar", args=[self.plazo.pk]), {
            "fuero": "civil", "nombre": "Apelar", "dias": 6, "norma": "CPCC art. 244",
            "activo": "on",
        })
        self.plazo.refresh_from_db()
        self.assertEqual((self.plazo.dias, self.plazo.validado_el), (6, None))
        self.assertTrue(Cambio.objects.filter(modelo="plazos.plazo").exists())

    def test_la_lista_de_plazos(self):
        respuesta = self.client.get(reverse("plazos_frecuentes"))
        self.assertContains(respuesta, "Contestar demanda (ordinario)")
        self.assertContains(respuesta, "Sin validar")

    def test_hay_acceso_desde_la_causa_y_el_menu(self):
        respuesta = self.client.get(reverse("ficha", args=[self.causa.pk]))
        self.assertContains(respuesta, f"{reverse('plazos')}?causa={self.causa.pk}")
