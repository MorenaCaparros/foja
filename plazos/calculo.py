"""Cómputo de plazos procesales de la Provincia de Buenos Aires.

Criterio: ante la duda, la fecha más temprana (y se avisa). Un día inhábil sin confirmar
se cuenta como hábil, así el vencimiento nunca se corre de más.

Fuentes y límites: docs/plazos.md. Sin validar con casos reales.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from agenda.models import DiaInhabil
from caducidad.calculo import MESES_DE_FERIA, rige

JURISDICCION = "Provincia de Buenos Aires"
NOMBRES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MARTES_Y_VIERNES = (1, 4)
HABIL, CORRIDOS = "habiles", "corridos"
UNIDADES = [(HABIL, "Días hábiles judiciales"), (CORRIDOS, "Días corridos")]
NOTIFICACIONES = [
    ("electronica", "Electrónica (queda disponible en el sistema)"),
    ("urgente", "Electrónica con urgencia justificada en la providencia"),
    ("nota", "Por ministerio de la ley (nota, martes y viernes)"),
    ("cedula", "Cédula o personal (fecha de entrega o del acta)"),
    ("directa", "Ya sé en qué fecha quedó notificada"),
]
# Fechas fuera de este rango son casi seguro un error de carga.
PRIMER_ANIO, ULTIMO_ANIO = 2000, 2100


def larga(fecha):
    return f"{NOMBRES[fecha.weekday()]} {fecha:%d/%m/%Y}"


class Calendario:
    """Qué días son hábiles para un departamento judicial."""

    def __init__(self, departamento="", inhabiles=None, jurisdiccion=JURISDICCION):
        if inhabiles is None:
            inhabiles = DiaInhabil.objects.all()
        self.departamento = departamento
        self.todos = [
            i for i in inhabiles if rige(i, jurisdiccion, i.departamento_judicial)
        ]
        self.rigen = [i for i in self.todos if rige(i, jurisdiccion, departamento)]

    def inhabil(self, fecha):
        """El día inhábil confirmado que cae en esa fecha, si lo hay."""
        return next(
            (i for i in self.rigen if not i.a_confirmar and i.desde <= fecha <= i.hasta), None,
        )

    def motivo(self, fecha):
        """Por qué no es hábil; cadena vacía si lo es."""
        dia = self.inhabil(fecha)
        if dia:
            return dia.motivo
        return NOMBRES[fecha.weekday()].capitalize() if fecha.weekday() >= 5 else ""

    def es_habil(self, fecha):
        return not self.motivo(fecha)

    def siguiente(self, fecha, paso=1):
        """El primer día hábil después de `fecha` (o antes, con paso=-1)."""
        un_dia = timedelta(days=paso)
        fecha += un_dia
        while not self.es_habil(fecha):
            fecha += un_dia
        return fecha

    def avisos(self, desde, hasta):
        """Qué le falta al calendario entre dos fechas para confiar en la cuenta."""
        avisos = []
        dudosos = sorted(
            (i for i in self.rigen if i.a_confirmar and i.desde <= hasta and i.hasta >= desde),
            key=lambda i: i.desde,
        )
        for dia in dudosos:
            cuando = f"{dia.desde:%d/%m/%Y}"
            if dia.hasta != dia.desde:
                cuando += f" al {dia.hasta:%d/%m/%Y}"
            avisos.append(
                f"«{dia.motivo}» ({cuando}) está a confirmar: se contó como hábil."
            )
        for anio in range(desde.year, hasta.year + 1):
            if not any(
                i.tipo == DiaInhabil.Tipo.FERIADO and i.desde.year == anio for i in self.rigen
            ):
                avisos.append(f"No hay feriados cargados para {anio}.")
            for mes, nombre in MESES_DE_FERIA.items():
                primero, ultimo = date(anio, mes, 1), date(anio, mes, 31)
                if ultimo < desde or primero > hasta:
                    continue
                if not any(
                    i.tipo == DiaInhabil.Tipo.FERIA and i.desde <= ultimo and i.hasta >= primero
                    for i in self.rigen
                ):
                    avisos.append(f"No hay feria cargada para {nombre} de {anio}.")
        otros = sorted({
            i.departamento_judicial for i in self.todos
            if i.departamento_judicial and i not in self.rigen
            and i.desde <= hasta and i.hasta >= desde
        })
        if otros and not self.departamento:
            avisos.append(
                "No se indicó el departamento judicial y hay días inhábiles locales en esas "
                f"fechas ({', '.join(otros)})."
            )
        return avisos


def notificacion(tipo, fecha, calendario):
    """Cuándo queda notificada. Devuelve (fecha, explicación, avisos)."""
    if tipo in ("electronica", "nota"):
        dia = fecha + timedelta(days=1)
        while dia.weekday() not in MARTES_Y_VIERNES:
            dia += timedelta(days=1)
        corrido = not calendario.es_habil(dia)
        if corrido:
            dia = calendario.siguiente(dia)
        origen = "quedar disponible" if tipo == "electronica" else "la fecha de la resolución"
        texto = f"Primer martes o viernes posterior a {origen}"
        if corrido:
            texto += " (no era hábil: pasa al siguiente día hábil)"
        avisos = []
        if tipo == "nota":
            avisos.append(
                "Por nota: no se produce si el expediente no estaba disponible y se dejó "
                "constancia (art. 133 CPCC)."
            )
        return dia, texto, avisos
    textos = {
        "urgente": "Con urgencia justificada, el mismo día en que queda disponible",
        "cedula": "El día de la entrega de la cédula o del acta",
        "directa": "Fecha de notificación indicada",
    }
    avisos = []
    if not calendario.es_habil(fecha):
        avisos.append(
            "La fecha cargada no es un día hábil. Se contó desde ella; revisá cuándo quedó "
            "realmente notificada."
        )
    return fecha, textos[tipo], avisos


def dias_por_distancia(kilometros):
    """Un día cada 200 km, o fracción que no baje de 100 (art. 158 CPCC)."""
    enteros, resto = divmod(kilometros, 200)
    return enteros + (1 if resto >= 100 else 0)


@dataclass
class Dia:
    fecha: date
    clase: str  # disponible, previo, notificado, contado, vence, gracia, inhabil, corrido
    texto: str
    numero: int | None = None


@dataclass
class Resultado:
    ingresada: date
    notificada: date
    explicacion: str
    empieza: date
    vence: date
    gracia: date | None
    dias: int
    distancia: int
    unidad: str
    detalle: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

    @property
    def total(self):
        return self.dias + self.distancia


def vencimiento(fecha, dias, calendario, tipo="directa", unidad=HABIL, kilometros=0):
    notificada, explicacion, avisos = notificacion(tipo, fecha, calendario)
    distancia = dias_por_distancia(kilometros) if unidad == HABIL else 0
    total = dias + distancia
    detalle = []

    def anotar(dia, clase, texto, numero=None):
        detalle.append(Dia(dia, clase, texto, numero))

    dia = fecha
    while dia < notificada:
        if dia == fecha:
            anotar(dia, "disponible", "Disponible" if tipo == "electronica" else "Resolución")
        else:
            anotar(dia, "inhabil" if calendario.motivo(dia) else "previo",
                   calendario.motivo(dia) or "Antes de la notificación")
        dia += timedelta(days=1)
    anotar(notificada, "notificado", "Queda notificada")

    dia, contados, empieza = notificada, 0, None
    while contados < total:
        dia += timedelta(days=1)
        motivo = calendario.motivo(dia)
        if unidad == HABIL and motivo:
            anotar(dia, "inhabil", motivo)
            continue
        contados += 1
        empieza = empieza or dia
        anotar(dia, "contado", f"Día {contados} de {total}", contados)
    vence = dia
    detalle[-1].clase = "vence"
    detalle[-1].texto = f"Vence (día {total} de {total})"

    gracia = None
    if unidad == HABIL:
        gracia = calendario.siguiente(vence)
        dia = vence + timedelta(days=1)
        while dia < gracia:
            anotar(dia, "inhabil", calendario.motivo(dia))
            dia += timedelta(days=1)
        anotar(gracia, "gracia", "Día de gracia")
    else:
        avisos.append(
            "En días corridos se cuentan también los inhábiles y no se calcula plazo de gracia."
        )
        if not calendario.es_habil(vence):
            avisos.append(
                f"El vencimiento cae en un día inhábil ({calendario.motivo(vence)}). "
                "No se corrió la fecha."
            )
    avisos += calendario.avisos(fecha, gracia or vence)
    return Resultado(
        fecha, notificada, explicacion, empieza, vence, gracia, dias, distancia, unidad,
        detalle, avisos,
    )


def hacia_atras(fecha, dias, calendario):
    """El n-ésimo día hábil anterior a `fecha`, sin contarla. Devuelve (fecha, detalle, avisos)."""
    detalle = [Dia(fecha, "notificado", "Fecha de referencia")]
    dia, contados = fecha, 0
    while contados < dias:
        dia -= timedelta(days=1)
        motivo = calendario.motivo(dia)
        if motivo:
            detalle.append(Dia(dia, "inhabil", motivo))
            continue
        contados += 1
        detalle.append(Dia(dia, "contado", f"{contados} día(s) hábil(es) antes", contados))
    detalle[-1].clase = "vence"
    detalle.reverse()
    avisos = calendario.avisos(dia, fecha)
    if not calendario.es_habil(fecha):
        avisos.insert(0, f"La fecha de referencia no es hábil ({calendario.motivo(fecha)}).")
    return dia, detalle, avisos


def entre(desde, hasta, calendario):
    """Días hábiles posteriores a `desde` y hasta `hasta` inclusive, con el desglose."""
    habiles, fines, motivos, detalle = 0, 0, {}, []
    dia = desde
    while dia < hasta:
        dia += timedelta(days=1)
        marcado = calendario.inhabil(dia)
        if marcado:
            motivos[marcado.motivo] = motivos.get(marcado.motivo, 0) + 1
            detalle.append(Dia(dia, "inhabil", marcado.motivo))
        elif dia.weekday() >= 5:
            fines += 1
            detalle.append(Dia(dia, "inhabil", calendario.motivo(dia)))
        else:
            habiles += 1
            detalle.append(Dia(dia, "contado", f"Hábil {habiles}", habiles))
    return {
        "habiles": habiles, "corridos": (hasta - desde).days, "fines": fines,
        "motivos": motivos, "detalle": detalle, "avisos": calendario.avisos(desde, hasta),
    }


MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre",
]


def meses(detalle, maximo=6):
    """El detalle armado como calendario mensual. Con plazos muy largos no se dibuja."""
    por_fecha = {d.fecha: d for d in detalle}
    if not por_fecha:
        return []
    primero, ultimo = min(por_fecha), max(por_fecha)
    anio, mes = primero.year, primero.month
    resultado = []
    while (anio, mes) <= (ultimo.year, ultimo.month):
        if len(resultado) == maximo:
            return []
        inicio = date(anio, mes, 1)
        siguiente = date(anio + mes // 12, mes % 12 + 1, 1)
        celdas = [None] * inicio.weekday()
        dia = inicio
        while dia < siguiente:
            celdas.append({"numero": dia.day, "dia": por_fecha.get(dia)})
            dia += timedelta(days=1)
        celdas += [None] * (-len(celdas) % 7)
        resultado.append({
            "titulo": f"{MESES[mes - 1].capitalize()} {anio}",
            "semanas": [celdas[i:i + 7] for i in range(0, len(celdas), 7)],
        })
        anio, mes = siguiente.year, siguiente.month
    return resultado
