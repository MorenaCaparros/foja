"""Liquidación por extinción del contrato de trabajo (LCT, ley 20.744).

MVP sin validar con liquidaciones reales. Las reglas y sus fuentes están en
docs/liquidacion.md. No consulta la base ni Django: solo hace cuentas.

Los importes son brutos y no incluyen intereses, actualización ni retenciones.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

# Vigencia general de la ley 27.802 (B.O. 6/3/2026).
REFORMA = date(2026, 3, 6)
# Desde acá no rigen las multas que derogó la ley 27.742.
LEY_BASES = date(2024, 7, 9)

SIN_CAUSA = "sin_causa"
INDIRECTO = "indirecto"
FUERZA_MAYOR = "fuerza_mayor"
FALLECIMIENTO = "fallecimiento"
CON_CAUSA = "con_causa"
RENUNCIA = "renuncia"
ACUERDO = "acuerdo"

MOTIVOS = [
    (SIN_CAUSA, "Despido sin causa"),
    (INDIRECTO, "Despido indirecto"),
    (CON_CAUSA, "Despido con causa"),
    (RENUNCIA, "Renuncia"),
    (ACUERDO, "Mutuo acuerdo"),
    (FUERZA_MAYOR, "Fuerza mayor o falta de trabajo (art. 247)"),
    (FALLECIMIENTO, "Fallecimiento (art. 248)"),
]
# Indemnización por antigüedad: cuánto de la del art. 245 corresponde.
PARTE_DEL_245 = {
    SIN_CAUSA: Decimal(1), INDIRECTO: Decimal(1),
    FUERZA_MAYOR: Decimal("0.5"), FALLECIMIENTO: Decimal("0.5"),
}
CON_PREAVISO = {SIN_CAUSA, INDIRECTO, FUERZA_MAYOR}

PISO = Decimal("0.67")
INDEMNIZACION = "Indemnizaciones"
FINAL = "Liquidación final"
OTROS = "Otros conceptos"


@dataclass
class Datos:
    ingreso: date
    egreso: date
    motivo: str
    sueldo: Decimal
    mejor_remuneracion: Decimal = None
    mejor_semestre: Decimal = None
    tope: Decimal = None
    aplicar_piso: bool = True
    en_prueba: bool = False
    preaviso_otorgado: bool = False
    vacaciones_gozadas: int = 0
    incluir_mes: bool = True
    sac_preaviso: bool = True
    sac_integracion: bool = True
    sac_vacaciones: bool = True
    # Lista de (concepto, importe); en negativo resta.
    otros: list = field(default_factory=list)


@dataclass
class Rubro:
    grupo: str
    concepto: str
    formula: str
    importe: Decimal


@dataclass
class Liquidacion:
    rubros: list
    avisos: list
    antiguedad: str
    periodos: int
    reforma: bool

    @property
    def total(self):
        return sum((r.importe for r in self.rubros), Decimal("0.00"))

    @property
    def grupos(self):
        """[(nombre, rubros, subtotal)] en el orden en que se muestran."""
        salida = []
        for nombre in (INDEMNIZACION, FINAL, OTROS):
            propios = [r for r in self.rubros if r.grupo == nombre]
            if propios:
                salida.append((nombre, propios, sum(r.importe for r in propios)))
        return salida


def redondear(valor):
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def pesos(valor):
    """1234567.5 -> '$ 1.234.567,50'."""
    texto = f"{redondear(abs(valor)):,.2f}".translate(str.maketrans(",.", ".,"))
    return f"{'-' if valor < 0 else ''}$ {texto}"


def sumar_meses(fecha, meses):
    anio, mes = divmod(fecha.year * 12 + fecha.month - 1 + meses, 12)
    mes += 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def antiguedad(ingreso, egreso):
    """(años, meses, días) trabajados, contando el día de ingreso y el de egreso."""
    fin = egreso + timedelta(days=1)
    meses = (fin.year - ingreso.year) * 12 + fin.month - ingreso.month
    if sumar_meses(ingreso, meses) > fin:
        meses -= 1
    dias = (fin - sumar_meses(ingreso, meses)).days
    return meses // 12, meses % 12, dias


def periodos_245(ingreso, egreso):
    """Un período por año, más uno si la fracción que sobra supera los tres meses."""
    anios, meses, dias = antiguedad(ingreso, egreso)
    return anios + (1 if (meses, dias) > (3, 0) else 0)


def dias_de_vacaciones(ingreso, anio):
    """Art. 150 LCT, con la antigüedad al 31 de diciembre."""
    anios, meses, dias = antiguedad(ingreso, date(anio, 12, 31))
    tiene = (anios, meses, dias)
    if tiene > (20, 0, 0):
        return 35
    if tiene > (10, 0, 0):
        return 28
    if tiene > (5, 0, 0):
        return 21
    return 14


def _plural(cantidad, singular, plural):
    return f"{cantidad} {singular if cantidad == 1 else plural}"


def liquidar(d):
    sueldo = d.sueldo
    mejor = d.mejor_remuneracion or sueldo
    semestre = d.mejor_semestre or sueldo
    reforma = d.egreso >= REFORMA
    anios, meses, dias = antiguedad(d.ingreso, d.egreso)
    texto_antiguedad = ", ".join([
        _plural(anios, "año", "años"), _plural(meses, "mes", "meses"),
        _plural(dias, "día", "días"),
    ])
    rubros, avisos = [], []

    def agregar(grupo, concepto, formula, importe):
        rubros.append(Rubro(grupo, concepto, formula, redondear(importe)))
        return rubros[-1].importe

    def sac_sobre(rubro_importe, concepto, grupo):
        agregar(grupo, f"SAC sobre {concepto}", f"{pesos(rubro_importe)} ÷ 12",
                rubro_importe / 12)

    parte = PARTE_DEL_245.get(d.motivo)
    prueba = d.en_prueba and d.motivo in CON_PREAVISO

    # Antigüedad (arts. 245, 247 y 248).
    periodos = 0
    if parte and not d.en_prueba:
        periodos = periodos_245(d.ingreso, d.egreso)
        base, detalle_base = mejor, f"base {pesos(mejor)}"
        if d.tope and mejor > d.tope:
            minimo = redondear(mejor * PISO)
            if d.aplicar_piso and minimo > d.tope:
                base = minimo
                detalle_base = (
                    f"base {pesos(minimo)} (67% de {pesos(mejor)}, porque el tope "
                    f"{pesos(d.tope)} es menor)"
                )
            else:
                base = d.tope
                detalle_base = f"base {pesos(d.tope)} (tope; la remuneración es {pesos(mejor)})"
        importe = base * periodos
        formula = f"{detalle_base} × {_plural(periodos, 'período', 'períodos')}"
        if importe < mejor:
            importe, formula = mejor, f"mínimo de un mes de sueldo: {pesos(mejor)}"
        if parte != 1:
            importe, formula = importe * parte, f"la mitad de ({formula})"
        articulo = {FUERZA_MAYOR: "247", FALLECIMIENTO: "248"}.get(d.motivo, "245")
        agregar(INDEMNIZACION, f"Indemnización por antigüedad (art. {articulo})", formula, importe)
        if not d.tope:
            avisos.append(
                "No se cargó el tope del convenio: la indemnización por antigüedad está sin tope."
            )
        elif mejor > d.tope and not reforma and d.aplicar_piso:
            avisos.append(
                "Para despidos anteriores al 6/3/2026 el piso del 67% surge de la "
                "jurisprudencia (fallo «Vizzoti»): confirmar que corresponda reclamarlo."
            )

    # Preaviso e integración del mes (arts. 231 a 233).
    if d.motivo in CON_PREAVISO and not d.preaviso_otorgado:
        if prueba:
            if not reforma:
                importe = sueldo * 15 / 30
                agregado = agregar(
                    INDEMNIZACION, "Preaviso omitido en período de prueba (arts. 231 y 232)",
                    f"{pesos(sueldo)} × 15 ÷ 30", importe,
                )
                if d.sac_preaviso:
                    sac_sobre(agregado, "preaviso", INDEMNIZACION)
        else:
            cantidad = 2 if d.egreso + timedelta(days=1) > sumar_meses(d.ingreso, 60) else 1
            agregado = agregar(
                INDEMNIZACION, "Indemnización sustitutiva de preaviso (arts. 231 y 232)",
                f"{pesos(sueldo)} × {_plural(cantidad, 'mes', 'meses')}", sueldo * cantidad,
            )
            if d.sac_preaviso:
                sac_sobre(agregado, "preaviso", INDEMNIZACION)

    dias_del_mes = calendar.monthrange(d.egreso.year, d.egreso.month)[1]
    restan = dias_del_mes - d.egreso.day
    if d.motivo in CON_PREAVISO and not d.preaviso_otorgado and not d.en_prueba and restan:
        agregado = agregar(
            INDEMNIZACION, "Integración del mes de despido (art. 233)",
            f"{pesos(sueldo)} × {restan} ÷ {dias_del_mes} días", sueldo * restan / dias_del_mes,
        )
        if d.sac_integracion:
            sac_sobre(agregado, "integración", INDEMNIZACION)

    # Liquidación final.
    if d.incluir_mes:
        desde = max(date(d.egreso.year, d.egreso.month, 1), d.ingreso)
        trabajados = (d.egreso - desde).days + 1
        agregar(
            FINAL, f"Días trabajados de {d.egreso:%m/%Y}",
            f"{pesos(sueldo)} × {trabajados} ÷ {dias_del_mes} días",
            sueldo * trabajados / dias_del_mes,
        )

    primero = d.egreso.month <= 6
    inicio = date(d.egreso.year, 1 if primero else 7, 1)
    fin = date(d.egreso.year, 6, 30) if primero else date(d.egreso.year, 12, 31)
    en_semestre = (d.egreso - max(inicio, d.ingreso)).days + 1
    largo = (fin - inicio).days + 1
    agregar(
        FINAL, "SAC proporcional (art. 123)",
        f"{pesos(semestre)} ÷ 2 × {en_semestre} ÷ {largo} días",
        semestre / 2 * en_semestre / largo,
    )

    corresponden = dias_de_vacaciones(d.ingreso, d.egreso.year)
    en_anio = (d.egreso - max(date(d.egreso.year, 1, 1), d.ingreso)).days + 1
    largo_anio = 366 if calendar.isleap(d.egreso.year) else 365
    proporcion = Decimal(corresponden) * en_anio / largo_anio
    a_pagar = max(redondear(proporcion - d.vacaciones_gozadas), Decimal(0))
    if a_pagar:
        detalle = f"{corresponden} días × {en_anio} ÷ {largo_anio}"
        if d.vacaciones_gozadas:
            detalle += f" − {d.vacaciones_gozadas} gozados"
        cantidad = f"{a_pagar:.2f}".replace(".", ",")
        agregado = agregar(
            FINAL, "Vacaciones no gozadas (art. 156)",
            f"({detalle} = {cantidad} días) × {pesos(sueldo)} ÷ 25", a_pagar * sueldo / 25,
        )
        if d.sac_vacaciones:
            sac_sobre(agregado, "vacaciones", FINAL)

    for concepto, importe in d.otros:
        agregar(OTROS, concepto, "cargado a mano", importe)

    # Avisos generales.
    if not reforma:
        avisos.append(
            "Egreso anterior al 6/3/2026: se aplica el régimen previo a la ley 27.802. "
            "La base del art. 245 se determina con las reglas de ese momento."
        )
    if d.egreso < LEY_BASES:
        avisos.append(
            "Egreso anterior al 9/7/2024: pueden corresponder multas que después derogó la "
            "ley 27.742 y que acá no se calculan."
        )
    if d.en_prueba and (anios, meses, dias) > (0, 6, 0):
        avisos.append(
            "Se marcó período de prueba con más de seis meses de antigüedad: solo vale si "
            "el convenio lo amplía."
        )
    if not d.en_prueba and (anios, meses, dias) <= (0, 6, 0) and parte:
        avisos.append("Antigüedad de seis meses o menos: revisar si estaba en período de prueba.")
    if (anios, meses) < (0, 6) and a_pagar:
        avisos.append(
            "Con menos de seis meses, las vacaciones pueden calcularse como un día cada "
            "veinte trabajados (art. 153): verificar el criterio."
        )
    if (d.egreso.month, d.egreso.day) >= (12, 18) or (d.egreso.month, d.egreso.day) == (6, 30):
        avisos.append(
            "Revisar si el aguinaldo de este semestre ya se pagó; en ese caso, restarlo."
        )

    return Liquidacion(rubros, avisos, texto_antiguedad, periodos, reforma)
