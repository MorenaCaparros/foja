from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import DiaInhabil
from expedientes.models import Expediente, Movimiento
from usuarios.models import Usuario

from .calculo import calcular, dia_habil_numero, evaluar, sumar_meses
from .models import Control, Regla, Suspension

PBA = "Provincia de Buenos Aires"


class Base(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.causa = Expediente.objects.create(caratula="Causa", fuero="civil")
        self.regla = Regla.objects.create(
            jurisdiccion=PBA, nombre="Prueba", meses=3, dias_intimacion=5,
            validada_el=date(2026, 1, 1),
        )

    def control(self, ultimo, **extra):
        datos = {"expediente": self.causa, "regla": self.regla, "ultimo_acto": ultimo}
        return Control.objects.create(**{**datos, **extra})

    def feria(self, desde, hasta, **extra):
        datos = {"tipo": "feria", "motivo": "Feria", "jurisdiccion": PBA}
        return DiaInhabil.objects.create(desde=desde, hasta=hasta, **{**datos, **extra})


@override_settings(LEX_DIAS_AVISO_CADUCIDAD=30)
class CalculoTests(Base):
    def calc(self, control, hoy=date(2026, 3, 10)):
        return calcular(control, hoy=hoy)

    def test_meses_de_fecha_a_fecha(self):
        self.assertEqual(sumar_meses(date(2026, 3, 2), 3), date(2026, 6, 2))
        self.assertEqual(sumar_meses(date(2026, 11, 30), 3), date(2027, 2, 28))
        self.assertEqual(sumar_meses(date(2027, 11, 30), 3), date(2028, 2, 29))
        self.assertEqual(sumar_meses(date(2026, 8, 31), 6), date(2027, 2, 28))

    def test_sin_ferias_vence_al_cumplirse_los_meses(self):
        resultado = self.calc(self.control(date(2026, 2, 2)))
        self.assertEqual(resultado.vence, date(2026, 5, 2))
        self.assertEqual(resultado.avisos, [])

    def test_la_feria_corre_el_vencimiento_tantos_dias_como_dura(self):
        self.feria(date(2026, 7, 20), date(2026, 7, 31))
        resultado = self.calc(self.control(date(2026, 6, 1)))
        self.assertEqual(resultado.sin_descuentos, date(2026, 9, 1))
        self.assertEqual(resultado.vence, date(2026, 9, 13))
        self.assertEqual(len(resultado.descuentos), 1)

    def test_acto_durante_la_feria_y_vencimiento_que_caeria_en_ella(self):
        self.feria(date(2026, 1, 1), date(2026, 1, 31))
        dentro = self.calc(self.control(date(2026, 1, 15)))
        # 90 días contados desde el 1 de febrero.
        self.assertEqual(dentro.vence, date(2026, 5, 1))
        self.feria(date(2026, 7, 20), date(2026, 7, 31))
        al_borde = self.calc(self.control(date(2026, 4, 25)))
        self.assertEqual(al_borde.vence, date(2026, 8, 6))

    def test_los_feriados_cuentan(self):
        DiaInhabil.objects.create(
            tipo="feriado", motivo="x", desde=date(2026, 3, 1), hasta=date(2026, 3, 31),
        )
        self.assertEqual(self.calc(self.control(date(2026, 2, 2))).vence, date(2026, 5, 2))

    def test_no_descuenta_ferias_ajenas_o_sin_confirmar_y_avisa(self):
        self.feria(date(2026, 7, 20), date(2026, 7, 31), jurisdiccion="Nación")
        control = self.control(date(2026, 6, 1))
        resultado = self.calc(control)
        self.assertEqual(resultado.vence, date(2026, 9, 1))
        self.assertIn("No hay feria cargada para julio de 2026", " ".join(resultado.avisos))
        self.feria(date(2026, 7, 20), date(2026, 7, 31), a_confirmar=True)
        resultado = self.calc(control)
        self.assertEqual(resultado.vence, date(2026, 9, 1))
        self.assertIn("está a confirmar", " ".join(resultado.avisos))

    def test_regla_que_no_descuenta_ferias(self):
        self.regla.descuenta_ferias = False
        self.feria(date(2026, 7, 20), date(2026, 7, 31))
        resultado = self.calc(self.control(date(2026, 6, 1)))
        self.assertEqual((resultado.vence, resultado.avisos), (date(2026, 9, 1), []))

    def test_suspension_corre_la_fecha_y_no_se_cuenta_dos_veces(self):
        self.feria(date(2026, 7, 20), date(2026, 7, 31))
        control = self.control(date(2026, 6, 1))
        Suspension.objects.create(
            control=control, desde=date(2026, 7, 25), hasta=date(2026, 8, 5), motivo="Acuerdo",
        )
        # Del 20/7 al 5/8 son 17 días excluidos.
        self.assertEqual(self.calc(control).vence, date(2026, 9, 18))

    def test_suspension_abierta_no_da_fecha(self):
        control = self.control(date(2026, 2, 2))
        Suspension.objects.create(control=control, desde=date(2026, 3, 1), motivo="Acuerdo")
        resultado = self.calc(control)
        self.assertEqual((resultado.estado, resultado.vence), ("suspendido", None))

    def test_estados_en_los_bordes(self):
        control = self.control(date(2026, 2, 2))  # vence 2/5
        casos = [
            (date(2026, 4, 1), "corriendo"), (date(2026, 4, 2), "pronto"),
            (date(2026, 5, 2), "pronto"), (date(2026, 5, 3), "expuesta"),
        ]
        for hoy, estado in casos:
            with self.subTest(hoy=hoy):
                self.assertEqual(self.calc(control, hoy).estado, estado)

    def test_intimacion_cuenta_dias_habiles_sin_saltear_dudosos(self):
        # 13/3/2026 es viernes.
        control = self.control(date(2026, 2, 2), intimada_el=date(2026, 3, 13))
        self.assertEqual(self.calc(control).limite_intimacion, date(2026, 3, 20))
        feriado = DiaInhabil.objects.create(
            tipo="feriado", motivo="x", desde=date(2026, 3, 16), hasta=date(2026, 3, 16),
            a_confirmar=True,
        )
        self.assertEqual(self.calc(control).limite_intimacion, date(2026, 3, 20))
        feriado.a_confirmar = False
        feriado.save()
        resultado = self.calc(control)
        self.assertEqual((resultado.estado, resultado.limite_intimacion), ("intimada", date(2026, 3, 23)))

    def test_asueto_de_otro_departamento_no_se_saltea(self):
        self.causa.departamento_judicial = "La Plata"
        DiaInhabil.objects.create(
            tipo="asueto", motivo="x", desde=date(2026, 3, 16), hasta=date(2026, 3, 16),
            departamento_judicial="Azul",
        )
        control = self.control(date(2026, 2, 2), intimada_el=date(2026, 3, 13))
        self.assertEqual(self.calc(control).limite_intimacion, date(2026, 3, 20))

    def test_dia_habil_numero_saltea_fines_de_semana(self):
        self.assertEqual(dia_habil_numero(date(2026, 3, 14), 1, []), date(2026, 3, 16))

    def test_avisa_si_falta_validar_o_si_ya_se_reactivo(self):
        self.regla.validada_el = None
        resultado = self.calc(self.control(date(2026, 2, 2), reactivada=True))
        texto = " ".join(resultado.avisos)
        self.assertIn("no fue validada", texto)
        self.assertIn("Riesgo alto", texto)

    def test_no_procede_y_cerrado(self):
        control = self.control(date(2020, 1, 1), cerrado=True)
        self.assertEqual(self.calc(control).estado, "cerrado")
        control.cerrado = False
        self.regla.procede = False
        self.assertEqual(self.calc(control).estado, "no_procede")

    def test_avisa_de_movimientos_posteriores_sin_reiniciar_solo(self):
        control = self.control(date(2026, 2, 2))
        Movimiento.objects.create(expediente=self.causa, fecha=date(2026, 4, 1), descripcion="x")
        resultado = evaluar(Control.objects.filter(pk=control.pk))[0].resultado
        self.assertEqual(resultado.vence, date(2026, 5, 2))
        self.assertIn("movimientos posteriores", " ".join(resultado.avisos))


class ReglasInicialesTests(TestCase):
    def test_vienen_cargadas_y_sin_validar(self):
        self.assertGreaterEqual(Regla.objects.count(), 16)
        self.assertFalse(Regla.objects.filter(validada_el__isnull=False).exists())
        laboral = Regla.objects.get(nombre__startswith="Laboral · demás")
        self.assertEqual((laboral.meses, laboral.dias_intimacion), (6, 5))
        self.assertFalse(Regla.objects.get(nombre__startswith="Sucesiones").procede)


class PantallaTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.abogada)
        self.hoy = timezone.localdate()

    def datos_regla(self, **extra):
        return {
            "jurisdiccion": "Santa Fe", "nombre": "Primera instancia", "procede": "on",
            "meses": 12, "descuenta_ferias": "on", "activa": "on", **extra,
        }

    def test_se_pueden_agregar_jurisdicciones_y_validar(self):
        self.client.post(reverse("regla_nueva"), self.datos_regla())
        regla = Regla.objects.get(jurisdiccion="Santa Fe")
        self.assertIsNone(regla.validada_el)
        self.client.post(reverse("regla_validar", args=[regla.pk]))
        regla.refresh_from_db()
        self.assertEqual((regla.validada_por, regla.validada_el), (self.abogada, self.hoy))

    def test_cambiar_el_plazo_quita_la_validacion_pero_las_notas_no(self):
        url = reverse("regla_editar", args=[self.regla.pk])
        base = self.datos_regla(
            jurisdiccion=PBA, nombre="Prueba", meses=3, dias_intimacion=5, notas="aclaración",
        )
        self.client.post(url, base)
        self.regla.refresh_from_db()
        self.assertIsNotNone(self.regla.validada_el)
        self.client.post(url, {**base, "meses": 4})
        self.regla.refresh_from_db()
        self.assertIsNone(self.regla.validada_el)

    def test_regla_sin_plazo_es_invalida_y_en_uso_no_se_borra(self):
        respuesta = self.client.post(reverse("regla_nueva"), self.datos_regla(meses=""))
        self.assertContains(respuesta, "Indicá los meses")
        self.control(self.hoy)
        self.client.post(reverse("regla_borrar", args=[self.regla.pk]))
        self.assertTrue(Regla.objects.filter(pk=self.regla.pk).exists())

    def test_crear_control_y_ver_todas_las_pantallas(self):
        datos = {"regla": self.regla.pk, "referencia": "Principal", "ultimo_acto": "2025-01-02"}
        self.client.post(reverse("control_nuevo", args=[self.causa.pk]), datos)
        control = Control.objects.get()
        Suspension.objects.create(
            control=control, desde=date(2025, 2, 1), hasta=date(2025, 2, 3), motivo="x",
        )
        for url in (
            reverse("caducidad"), reverse("reglas"), reverse("feriados"), reverse("inicio"),
            reverse("control", args=[control.pk]), reverse("ficha", args=[self.causa.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        for url in (reverse("inicio"), reverse("ficha", args=[self.causa.pk])):
            self.assertContains(self.client.get(url), "Expuesta a caducidad")
        for nombre in ("control_editar", "control_acto", "control_borrar", "suspension_nueva"):
            self.assertEqual(self.client.get(reverse(nombre, args=[control.pk])).status_code, 200)

    def test_rechaza_fechas_futuras(self):
        manana = self.hoy + timedelta(days=1)
        datos = {"regla": self.regla.pk, "referencia": "P", "ultimo_acto": manana.isoformat()}
        self.client.post(reverse("control_nuevo", args=[self.causa.pk]), datos)
        self.assertFalse(Control.objects.exists())

    def test_registrar_un_acto_tras_intimacion_reinicia_y_marca_el_riesgo(self):
        control = self.control(date(2025, 1, 2), intimada_el=date(2025, 6, 1))
        url = reverse("control_acto", args=[control.pk])
        self.client.post(url, {"fecha": "2024-12-01", "acto": "viejo"})
        self.client.post(url, {"fecha": self.hoy.isoformat(), "acto": "Pedido de prueba"})
        control.refresh_from_db()
        self.assertEqual(
            (control.ultimo_acto, control.intimada_el, control.reactivada),
            (self.hoy, None, True),
        )

    def test_permisos(self):
        control = self.control(self.hoy)
        self.client.force_login(
            Usuario.objects.create_user("adm", password="x", rol="administrativo")
        )
        self.assertEqual(self.client.get(reverse("control", args=[control.pk])).status_code, 200)
        for url in (
            reverse("control_editar", args=[control.pk]),
            reverse("regla_editar", args=[self.regla.pk]),
            reverse("regla_validar", args=[self.regla.pk]),
            reverse("inhabil_nuevo"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url).status_code, 403)


class FeriadosEnPantallaTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.abogada)

    def test_confirmar_hace_que_se_descuente_y_se_conserve(self):
        feria = self.feria(
            date(2026, 7, 20), date(2026, 7, 31), a_confirmar=True, origen="feria",
        )
        control = self.control(date(2026, 6, 1))
        self.assertEqual(calcular(control).vence, date(2026, 9, 1))
        self.client.post(reverse("inhabil_confirmar", args=[feria.pk]))
        feria.refresh_from_db()
        self.assertEqual((feria.a_confirmar, feria.origen), (False, ""))
        self.assertEqual(calcular(control).vence, date(2026, 9, 13))

    def test_importar_desde_la_aplicacion_cuando_no_hay_oficial(self):
        from unittest.mock import patch

        from agenda import feriados

        error = feriados.ErrorFeriados("El calendario oficial 2027 todavía no está publicado.")
        with patch.object(feriados, "descargar", side_effect=error):
            self.client.post(reverse("feriados_importar"), {"anio": "2027"})
        cargados = DiaInhabil.objects.filter(desde__year=2027)
        self.assertEqual(cargados.count(), 16)
        self.assertFalse(cargados.filter(a_confirmar=False).exists())
        # Los trasladables van en la fecha a la que pasan.
        self.assertTrue(cargados.filter(desde=date(2027, 6, 21)).exists())
        self.assertFalse(cargados.filter(desde=date(2027, 6, 17)).exists())

    def test_las_ferias_sugeridas_no_se_repiten(self):
        from agenda import feriados

        self.assertEqual(feriados.cargar_ferias(2026), 2)
        self.assertEqual(feriados.cargar_ferias(2026), 0)
        self.assertEqual(DiaInhabil.objects.filter(a_confirmar=True).count(), 2)
