from datetime import date
from decimal import Decimal

from django import forms
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from expedientes.models import Escrito, Expediente
from usuarios.models import Usuario

from . import calculo
from .forms import leer_importe


def liquidar(**extra):
    datos = {
        "ingreso": date(2020, 3, 1), "egreso": date(2026, 6, 15),
        "motivo": calculo.SIN_CAUSA, "sueldo": Decimal("1000000"),
    }
    datos.update(extra)
    return calculo.liquidar(calculo.Datos(**datos))


def importes(resultado):
    return {r.concepto.split(" (")[0]: r.importe for r in resultado.rubros}


class AntiguedadTests(SimpleTestCase):
    def test_cuenta_el_dia_de_ingreso_y_el_de_egreso(self):
        self.assertEqual(calculo.antiguedad(date(2020, 3, 1), date(2021, 2, 28)), (1, 0, 0))
        self.assertEqual(calculo.antiguedad(date(2020, 3, 1), date(2020, 3, 1)), (0, 0, 1))

    def test_la_fraccion_tiene_que_superar_tres_meses(self):
        ingreso = date(2020, 1, 1)
        self.assertEqual(calculo.periodos_245(ingreso, date(2022, 3, 31)), 2)
        self.assertEqual(calculo.periodos_245(ingreso, date(2022, 4, 1)), 3)

    def test_dias_de_vacaciones_segun_antiguedad(self):
        casos = [(2022, 14), (2020, 21), (2015, 28), (2000, 35)]
        for anio, dias in casos:
            self.assertEqual(calculo.dias_de_vacaciones(date(anio, 1, 1), 2026), dias, anio)

    def test_cinco_anios_justos_son_catorce_dias(self):
        self.assertEqual(calculo.dias_de_vacaciones(date(2022, 1, 1), 2026), 14)


class LiquidacionTests(SimpleTestCase):
    def test_despido_sin_causa_completo(self):
        resultado = liquidar()
        valores = importes(resultado)
        # 6 años, 3 meses y 15 días: la fracción pasa los tres meses.
        self.assertEqual(resultado.periodos, 7)
        self.assertEqual(valores["Indemnización por antigüedad"], Decimal("7000000.00"))
        self.assertEqual(valores["Indemnización sustitutiva de preaviso"], Decimal("2000000.00"))
        self.assertEqual(valores["SAC sobre preaviso"], Decimal("166666.67"))
        self.assertEqual(valores["Integración del mes de despido"], Decimal("500000.00"))
        self.assertEqual(valores["Días trabajados de 06/2026"], Decimal("500000.00"))
        # 500.000 × 166 ÷ 181
        self.assertEqual(valores["SAC proporcional"], Decimal("458563.54"))
        # 21 días × 166 ÷ 365 = 9,55 días × 40.000
        self.assertEqual(valores["Vacaciones no gozadas"], Decimal("382000.00"))
        self.assertEqual(resultado.total, sum(r.importe for r in resultado.rubros))

    def test_tope_sin_bajar_del_67_por_ciento(self):
        con_piso = importes(liquidar(tope=Decimal("500000")))
        self.assertEqual(con_piso["Indemnización por antigüedad"], Decimal("4690000.00"))
        sin_piso = importes(liquidar(tope=Decimal("500000"), aplicar_piso=False))
        self.assertEqual(sin_piso["Indemnización por antigüedad"], Decimal("3500000.00"))

    def test_tope_que_no_baja_tanto(self):
        valores = importes(liquidar(tope=Decimal("800000")))
        self.assertEqual(valores["Indemnización por antigüedad"], Decimal("5600000.00"))

    def test_usa_la_mejor_remuneracion_solo_en_la_antiguedad(self):
        valores = importes(liquidar(mejor_remuneracion=Decimal("1200000")))
        self.assertEqual(valores["Indemnización por antigüedad"], Decimal("8400000.00"))
        self.assertEqual(valores["Indemnización sustitutiva de preaviso"], Decimal("2000000.00"))

    def test_minimo_de_un_mes(self):
        resultado = liquidar(ingreso=date(2026, 4, 1))
        self.assertEqual(
            importes(resultado)["Indemnización por antigüedad"], Decimal("1000000.00"),
        )

    def test_fuerza_mayor_y_fallecimiento_pagan_la_mitad(self):
        mayor = importes(liquidar(motivo=calculo.FUERZA_MAYOR))
        self.assertEqual(mayor["Indemnización por antigüedad"], Decimal("3500000.00"))
        self.assertIn("Indemnización sustitutiva de preaviso", mayor)
        muerte = importes(liquidar(motivo=calculo.FALLECIMIENTO))
        self.assertEqual(muerte["Indemnización por antigüedad"], Decimal("3500000.00"))
        self.assertNotIn("Indemnización sustitutiva de preaviso", muerte)
        self.assertNotIn("Integración del mes de despido", muerte)

    def test_renuncia_y_despido_con_causa_solo_liquidacion_final(self):
        for motivo in (calculo.RENUNCIA, calculo.CON_CAUSA, calculo.ACUERDO):
            resultado = liquidar(motivo=motivo)
            self.assertEqual({r.grupo for r in resultado.rubros}, {calculo.FINAL}, motivo)

    def test_con_preaviso_dado_no_hay_sustitutiva_ni_integracion(self):
        valores = importes(liquidar(preaviso_otorgado=True))
        self.assertNotIn("Indemnización sustitutiva de preaviso", valores)
        self.assertNotIn("Integración del mes de despido", valores)
        self.assertIn("Indemnización por antigüedad", valores)

    def test_un_mes_de_preaviso_hasta_cinco_anios(self):
        justo = importes(liquidar(ingreso=date(2021, 6, 16)))
        self.assertEqual(justo["Indemnización sustitutiva de preaviso"], Decimal("1000000.00"))
        mas = importes(liquidar(ingreso=date(2021, 6, 15)))
        self.assertEqual(mas["Indemnización sustitutiva de preaviso"], Decimal("2000000.00"))

    def test_ultimo_dia_del_mes_sin_integracion(self):
        valores = importes(liquidar(egreso=date(2026, 6, 30)))
        self.assertNotIn("Integración del mes de despido", valores)

    def test_periodo_de_prueba_segun_la_fecha(self):
        nuevo = importes(liquidar(ingreso=date(2026, 4, 1), en_prueba=True))
        self.assertEqual(
            set(nuevo),
            {"Días trabajados de 06/2026", "SAC proporcional", "Vacaciones no gozadas",
             "SAC sobre vacaciones"},
        )
        viejo = importes(liquidar(
            ingreso=date(2025, 11, 1), egreso=date(2026, 3, 5), en_prueba=True,
        ))
        self.assertEqual(
            viejo["Preaviso omitido en período de prueba"], Decimal("500000.00"),
        )
        self.assertNotIn("Indemnización por antigüedad", viejo)

    def test_avisa_segun_el_regimen(self):
        anterior = " ".join(liquidar(egreso=date(2024, 5, 2)).avisos)
        self.assertIn("anterior al 6/3/2026", anterior)
        self.assertIn("anterior al 9/7/2024", anterior)
        actual = " ".join(liquidar().avisos)
        self.assertNotIn("anterior al", actual)
        self.assertIn("sin tope", actual)

    def test_descuenta_vacaciones_gozadas_y_suma_otros(self):
        resultado = liquidar(
            vacaciones_gozadas=15, otros=[("Ya pagado", Decimal("-100000"))],
        )
        valores = importes(resultado)
        self.assertNotIn("Vacaciones no gozadas", valores)
        self.assertEqual(valores["Ya pagado"], Decimal("-100000.00"))

    def test_formato_de_pesos(self):
        self.assertEqual(calculo.pesos(Decimal("1234567.5")), "$ 1.234.567,50")
        self.assertEqual(calculo.pesos(Decimal("-20")), "-$ 20,00")


class ImporteTests(SimpleTestCase):
    def test_formas_de_escribir(self):
        for texto, valor in [
            ("1.234.567,89", "1234567.89"), ("1234567,89", "1234567.89"),
            ("1234567.89", "1234567.89"), ("$ 1.500", "1500"), ("-200.000", "-200000"),
        ]:
            self.assertEqual(leer_importe(texto), Decimal(valor), texto)

    def test_rechaza_lo_que_no_es_un_importe(self):
        for texto in ("mucho", "1,2,3", "1e9", "NaN", "", "9" * 20):
            with self.assertRaises(forms.ValidationError, msg=texto):
                leer_importe(texto)


class PantallaTests(TestCase):
    def setUp(self):
        self.abogada = Usuario.objects.create_user("abogada", password="x", rol="abogado")
        self.administrativa = Usuario.objects.create_user(
            "admin1", password="x", rol="administrativo",
        )
        self.causa = Expediente.objects.create(caratula="Causa inventada", fuero="laboral")
        self.client.force_login(self.abogada)
        self.url = reverse("liquidacion")

    def datos(self, **extra):
        return {
            "motivo": "sin_causa", "ingreso": "2020-03-01", "egreso": "2026-06-15",
            "sueldo": "1.000.000", "aplicar_piso": "on", "incluir_mes": "on", **extra,
        }

    def test_pide_ingresar(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_abre_vacia(self):
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Liquidación laboral")
        self.assertNotContains(respuesta, "con-error")

    def test_calcula_y_muestra_cada_formula(self):
        respuesta = self.client.post(self.url, self.datos())
        self.assertContains(respuesta, "$ 7.000.000,00")
        self.assertContains(respuesta, "× 7 períodos")
        self.assertNotContains(respuesta, "Guardar en la causa")
        self.assertFalse(Escrito.objects.exists())

    def test_marca_los_datos_mal_cargados(self):
        respuesta = self.client.post(self.url, self.datos(
            egreso="2019-01-01", otros="Sin importe",
        ))
        self.assertContains(respuesta, "Falta «concepto: importe»")
        respuesta = self.client.post(self.url, self.datos(egreso="2019-01-01"))
        self.assertContains(respuesta, "No puede ser anterior al ingreso")

    def test_guarda_como_escrito_de_la_causa(self):
        url = f"{self.url}?causa={self.causa.pk}"
        self.assertContains(self.client.post(url, self.datos()), "Guardar en la causa")
        respuesta = self.client.post(url, self.datos(guardar="1", otros="<b>Bono</b>: 10"))
        escrito = Escrito.objects.get()
        self.assertRedirects(respuesta, reverse("escrito_ver", args=[escrito.pk]))
        self.assertEqual(escrito.expediente, self.causa)
        self.assertIn("TOTAL: $", escrito.texto)
        self.assertIn("&lt;b&gt;Bono", escrito.html)

    def test_sin_permiso_de_escritos_no_guarda(self):
        self.client.force_login(self.administrativa)
        url = f"{self.url}?causa={self.causa.pk}"
        self.assertNotContains(self.client.post(url, self.datos()), "Guardar en la causa")
        self.assertEqual(self.client.post(url, self.datos(guardar="1")).status_code, 403)
        self.assertFalse(Escrito.objects.exists())
