from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from expedientes.models import Expediente, Parte
from honorarios.models import PESOS, Honorario, Pago
from personas.models import Persona
from usuarios.models import Usuario

from .conflictos import revisar
from .models import Consulta


class ConsultaTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.client.force_login(self.abogada)
        self.persona = Persona.objects.create(apellido="Ríos", nombre="Ana")

    def consulta(self, **extra):
        datos = {"persona": self.persona, "asunto": "Despido"}
        return Consulta.objects.create(**{**datos, **extra})

    def datos(self, **extra):
        return {"asunto": "Alimentos", "fecha": "2026-11-28", **extra}

    def parte(self, persona, rol):
        causa = Expediente.objects.create(caratula=f"Causa {rol}", fuero="civil")
        Parte.objects.create(expediente=causa, persona=persona, rol=rol)

    def test_cargar_con_persona_nueva(self):
        url = reverse("consulta_nueva")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, self.datos(apellido="Nuevo", dni="1.234.567"))
        self.assertEqual(Consulta.objects.get().persona.dni, "1234567")

    def test_si_algo_falla_no_queda_la_persona_suelta(self):
        url = reverse("consulta_nueva")
        Persona.objects.filter(pk=self.persona.pk).update(dni="999")
        casos = [
            {"apellido": "Nuevo", "asunto": "", "fecha": "2026-11-28"},
            self.datos(apellido="Nuevo", dni="999"),
            self.datos(apellido="Nuevo", persona=self.persona.pk),
            self.datos(),
        ]
        for datos in casos:
            with self.subTest(datos=datos):
                self.assertEqual(self.client.post(url, datos).status_code, 200)
        self.assertEqual((Persona.objects.count(), Consulta.objects.count()), (1, 0))

    def test_avisa_si_quien_consulta_fue_contraparte(self):
        self.parte(self.persona, "contrario")
        self.assertEqual(len(revisar(self.consulta())), 1)

    def test_avisa_si_la_contraparte_es_cliente_aunque_cambie_el_orden(self):
        cliente = Persona.objects.create(apellido="Gómez", nombre="Luis")
        self.parte(cliente, "cliente")
        consulta = self.consulta(contraparte="luis gomez")
        self.assertEqual(len(revisar(consulta)), 1)
        pantalla = self.client.get(reverse("consulta", args=[consulta.pk]))
        self.assertContains(pantalla, "Posible conflicto")

    def test_sin_coincidencias_no_avisa(self):
        self.parte(Persona.objects.create(apellido="Otro"), "cliente")
        for contraparte in ("", "de", "Inexistente"):
            self.assertEqual(revisar(self.consulta(contraparte=contraparte)), [])

    def test_abrir_la_causa_una_sola_vez(self):
        consulta = self.consulta(contraparte="Empresa", proximo_contacto=timezone.localdate())
        url = reverse("consulta_convertir", args=[consulta.pk])
        self.assertContains(self.client.get(url), "Ríos, Ana c/ Empresa s/ Despido")
        datos = {"caratula": "Ríos c/ Empresa", "fuero": "laboral", "estado": "extrajudicial"}
        self.client.post(url, datos)
        self.client.post(url, datos)
        consulta.refresh_from_db()
        self.assertEqual(Expediente.objects.count(), 1)
        self.assertEqual(consulta.estado, "convertida")
        self.assertIsNone(consulta.proximo_contacto)
        self.assertEqual(consulta.expediente.partes.get().rol, "cliente")

    def test_no_se_marca_como_causa_a_mano(self):
        consulta = self.consulta()
        datos = {**self.datos(), "persona": self.persona.pk, "estado": "convertida"}
        self.client.post(reverse("consulta_editar", args=[consulta.pk]), datos)
        consulta.refresh_from_db()
        self.assertEqual(consulta.estado, "nueva")

    def test_el_inicio_recuerda_a_quien_llamar(self):
        hoy = timezone.localdate()
        self.consulta(asunto="Hoy", proximo_contacto=hoy)
        self.consulta(asunto="Futura", proximo_contacto=hoy + timedelta(days=3))
        self.consulta(asunto="Descartada", proximo_contacto=hoy, estado="descartada")
        inicio = self.client.get(reverse("inicio"))
        self.assertEqual([c.asunto for c in inicio.context["a_contactar"]], ["Hoy"])

    def test_tablero(self):
        self.consulta()
        self.assertContains(self.client.get(reverse("consultas")), "Despido")
        self.assertContains(self.client.get(reverse("consultas"), {"todas": "1"}), "No avanzó")


class NumerosTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.persona = Persona.objects.create(apellido="Inventada", nombre="Eva")

    def consulta(self, estado="nueva", origen="", fecha="2026-03-01", cobrado=()):
        causa = None
        if estado == "convertida":
            causa = Expediente.objects.create(caratula="Causa inventada", fuero="civil")
            honorario = Honorario.objects.create(
                expediente=causa, persona=self.persona, concepto="Acuerdo",
                unidad=PESOS, cantidad=Decimal("100000"),
            )
            for pesos in cobrado:
                Pago.objects.create(
                    honorario=honorario, pesos=Decimal(pesos), unidades=Decimal(pesos),
                )
        return Consulta.objects.create(
            persona=self.persona, asunto="Despido", estado=estado, origen=origen,
            fecha=fecha, expediente=causa,
        )

    def ver(self, usuario=None, **parametros):
        self.client.force_login(usuario or self.abogada)
        return self.client.get(reverse("consultas_numeros"), parametros)

    def test_porcentaje_sobre_las_definidas_y_agrupa_el_origen_sin_acentos(self):
        self.consulta("convertida", "Recomendación", cobrado=("1000.50", "500"))
        self.consulta("descartada", "recomendacion ")
        self.consulta("descartada", "RECOMENDACIÓN")
        self.consulta("nueva", "Recomendación")
        self.consulta("nueva")
        respuesta = self.ver(anio="2026")
        totales, grupos = respuesta.context["totales"], respuesta.context["grupos"]
        self.assertEqual((totales.total, totales.convertidas, totales.abiertas), (5, 1, 2))
        self.assertEqual(totales.porcentaje, 33)
        self.assertEqual(totales.cobrado, Decimal("1500.50"))
        self.assertEqual(
            [(g.nombre, g.total, g.porcentaje) for g in grupos],
            [("Recomendación", 4, 33), ("Sin anotar", 1, None)],
        )
        self.assertContains(respuesta, "1.500,50")

    def test_filtra_por_el_ano_de_la_consulta(self):
        self.consulta(fecha="2025-12-31")
        self.consulta(fecha="2026-01-01")
        self.assertEqual(self.ver(anio="2025").context["totales"].total, 1)
        self.assertEqual(self.ver(anio="todos").context["totales"].total, 2)
        # Un valor raro cae en el año por defecto, sin error.
        self.assertEqual(self.ver(anio="x").context["totales"].total, 1)

    def test_sin_consultas(self):
        self.assertContains(self.ver(), "No hay consultas")

    def test_quien_no_ve_honorarios_no_ve_lo_cobrado(self):
        self.consulta("convertida", cobrado=("98765",))
        procurador = Usuario.objects.create_user("procurador", password="x", rol="procurador")
        respuesta = self.ver(procurador, anio="2026")
        self.assertNotContains(respuesta, "Cobrado")
        self.assertNotContains(respuesta, "98.765")
        self.assertEqual(respuesta.context["totales"].cobrado, 0)

    def test_sugiere_los_origenes_ya_usados(self):
        self.consulta(origen="Redes sociales")
        self.client.force_login(self.abogada)
        self.assertContains(
            self.client.get(reverse("consulta_nueva")), '<option value="Redes sociales">',
        )
