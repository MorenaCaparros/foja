"""Cálculo de la caducidad de instancia.

Criterio: ante la duda, la fecha más temprana (y se avisa). Solo se descuentan ferias
confirmadas y suspensiones cargadas. Los feriados y asuetos cuentan como días del plazo.
No se suma plazo de gracia.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from agenda.models import DiaInhabil
from comun.texto import normalizar

MESES_DE_FERIA = {1: "enero", 7: "julio"}
# El orden va de más a menos urgente.
ESTADOS = {
    "intimada": "Intimada",
    "expuesta": "Expuesta a caducidad",
    "pronto": "Vence pronto",
    "corriendo": "En curso",
    "suspendido": "Suspendido",
    "no_procede": "No procede",
    "cerrado": "Sin control",
}
URGENTES = ("intimada", "expuesta", "pronto")


@dataclass
class Resultado:
    estado: str
    vence: date | None = None
    sin_descuentos: date | None = None
    dias_restantes: int | None = None
    limite_intimacion: date | None = None
    descuentos: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

    @property
    def nombre_estado(self):
        return ESTADOS[self.estado]

    @property
    def urgente(self):
        return self.estado in URGENTES

    @property
    def orden(self):
        fecha = self.limite_intimacion if self.estado == "intimada" else self.vence
        return (list(ESTADOS).index(self.estado), fecha or date.min)


def sumar_meses(fecha, meses):
    """De fecha a fecha; si ese día no existe en el mes final, el último (CCyC art. 6)."""
    indice = fecha.year * 12 + fecha.month - 1 + meses
    anio, mes = indice // 12, indice % 12 + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def rige(dia, jurisdiccion, departamento=""):
    if dia.jurisdiccion and normalizar(dia.jurisdiccion) != normalizar(jurisdiccion):
        return False
    local = normalizar(dia.departamento_judicial)
    return not local or local == normalizar(departamento)


def _fechas(desde, hasta):
    while desde <= hasta:
        yield desde
        desde += timedelta(days=1)


def dia_habil_numero(desde, cantidad, inhabiles):
    """El enésimo día hábil posterior a `desde`."""
    dia = desde
    while cantidad > 0:
        dia += timedelta(days=1)
        if dia.weekday() < 5 and not any(i.desde <= dia <= i.hasta for i in inhabiles):
            cantidad -= 1
    return dia


def calcular(control, inhabiles=None, hoy=None):
    hoy = hoy or timezone.localdate()
    regla = control.regla
    if control.cerrado:
        return Resultado("cerrado")
    if not regla.procede:
        return Resultado("no_procede")
    if inhabiles is None:
        inhabiles = list(DiaInhabil.objects.all())

    resultado = Resultado("corriendo")
    if not regla.validada_el:
        resultado.avisos.append("La regla todavía no fue validada por un abogado o abogada.")
    if control.reactivada:
        resultado.avisos.append(
            "Riesgo alto: ya se reactivó tras una intimación. Si vuelve a vencer, podría "
            "decretarse sin intimar de nuevo (en Provincia, art. 315 CPCC: verificar requisitos)."
        )

    inicio = control.ultimo_acto
    resultado.sin_descuentos = sumar_meses(inicio, regla.meses)
    ferias = [
        i for i in inhabiles
        if i.tipo == DiaInhabil.Tipo.FERIA and not i.departamento_judicial
        and rige(i, regla.jurisdiccion)
    ] if regla.descuenta_ferias else []
    suspensiones = list(control.suspensiones.all())
    abierta = next((s for s in suspensiones if s.hasta is None), None)

    excluidos = set()
    for feria in ferias:
        if not feria.a_confirmar:
            excluidos.update(_fechas(feria.desde, feria.hasta))
    for suspension in suspensiones:
        if suspension.hasta:
            excluidos.update(_fechas(suspension.desde, suspension.hasta))

    # Se cuentan tantos días como tiene el plazo, salteando los excluidos.
    faltan = (resultado.sin_descuentos - inicio).days
    vence = inicio
    while faltan > 0:
        vence += timedelta(days=1)
        if vence not in excluidos:
            faltan -= 1
    resultado.vence = vence

    for feria in sorted(ferias, key=lambda f: f.desde):
        if feria.hasta <= inicio or feria.desde > vence:
            continue
        if feria.a_confirmar:
            resultado.avisos.append(
                f"No se descontó «{feria.motivo}» ({feria.desde:%d/%m/%Y}): está a confirmar."
            )
        else:
            resultado.descuentos.append((feria.desde, feria.hasta, feria.motivo))
    resultado.descuentos += [
        (s.desde, s.hasta, f"Suspensión: {s.motivo}")
        for s in suspensiones if s.hasta and s.hasta > inicio and s.desde <= vence
    ]
    if regla.descuenta_ferias:
        for anio in range(inicio.year, vence.year + 1):
            for mes, nombre in MESES_DE_FERIA.items():
                primero, ultimo = date(anio, mes, 1), date(anio, mes, 31)
                if ultimo <= inicio or primero > vence:
                    continue
                if not any(f.desde <= ultimo and f.hasta >= primero for f in ferias):
                    resultado.avisos.append(
                        f"No hay feria cargada para {nombre} de {anio}: si la hubo, "
                        "la fecha real es posterior."
                    )

    resultado.dias_restantes = (vence - hoy).days
    if control.intimada_el:
        resultado.estado = "intimada"
        if regla.dias_intimacion:
            # Un inhábil sin confirmar no se saltea: así el límite nunca se corre de más.
            aplican = [
                i for i in inhabiles
                if not i.a_confirmar
                and rige(i, regla.jurisdiccion, control.expediente.departamento_judicial)
            ]
            resultado.limite_intimacion = dia_habil_numero(
                control.intimada_el, regla.dias_intimacion, aplican,
            )
        else:
            resultado.avisos.append("La regla no indica el plazo para responder: calcularlo a mano.")
    elif abierta:
        resultado.estado, resultado.vence, resultado.dias_restantes = "suspendido", None, None
    elif hoy > vence:
        resultado.estado = "expuesta"
    elif resultado.dias_restantes <= settings.LEX_DIAS_AVISO_CADUCIDAD:
        resultado.estado = "pronto"
    return resultado


def evaluar(controles):
    """Calcula varios controles de una vez, ordenados de más a menos urgente."""
    inhabiles = list(DiaInhabil.objects.all())
    controles = list(
        controles.select_related("regla", "expediente").prefetch_related("suspensiones")
    )
    hoy = timezone.localdate()
    for control in controles:
        control.resultado = calcular(control, inhabiles, hoy)
        if not control.resultado.vence:
            continue
        posterior = control.expediente.movimientos.filter(
            fecha__gt=control.ultimo_acto, fecha__lte=hoy,
        ).order_by("-fecha").first()
        if posterior:
            control.resultado.avisos.append(
                "Hay movimientos posteriores al acto marcado "
                f"(último: {posterior.fecha:%d/%m/%Y}). Revisar si alguno impulsa el proceso."
            )
    return sorted(controles, key=lambda c: c.resultado.orden)
