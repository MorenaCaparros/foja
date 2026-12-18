"""Honorarios en pesos o en unidades arancelarias (por ejemplo, JUS).

El valor de cada unidad se carga como dato, con su fecha de vigencia: no hay valores
fijos en el código.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from estudios.base import DelEstudio

PESOS = "ARS"
CENTAVO = Decimal("0.01")
FRACCION = Decimal("0.0001")
POSITIVO = [MinValueValidator(Decimal("0.0001"))]


class ValorUnidad(DelEstudio):
    unidad = models.CharField(max_length=20, default="JUS")
    vigente_desde = models.DateField()
    pesos = models.DecimalField(max_digits=14, decimal_places=2, validators=POSITIVO)
    norma = models.CharField("acordada o fuente", max_length=200, blank=True)

    class Meta:
        ordering = ["unidad", "-vigente_desde"]
        verbose_name = "valor de unidad"
        verbose_name_plural = "valores de unidades"
        constraints = [
            models.UniqueConstraint(
                fields=["estudio", "unidad", "vigente_desde"], name="valor_unico_por_fecha",
                violation_error_message="Ya hay un valor para esa unidad en esa fecha.",
            ),
        ]

    def clean(self):
        self.unidad = self.unidad.strip().upper()

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.unidad} $ {self.pesos} desde {self.vigente_desde:%d/%m/%Y}"


class Honorario(DelEstudio):
    expediente = models.ForeignKey(
        "expedientes.Expediente", null=True, blank=True,
        on_delete=models.PROTECT, related_name="honorarios",
    )
    persona = models.ForeignKey(
        "personas.Persona", on_delete=models.PROTECT, related_name="honorarios",
        verbose_name="quién debe pagar",
    )
    concepto = models.CharField(max_length=200)
    fecha = models.DateField("fecha de regulación o acuerdo", default=timezone.localdate)
    unidad = models.CharField(max_length=20, default="JUS")
    cantidad = models.DecimalField(max_digits=14, decimal_places=4, validators=POSITIVO)
    notas = models.TextField(blank=True)

    class Meta:
        ordering = ["fecha", "pk"]

    def __str__(self):
        return f"{self.concepto} — {self.persona}"

    @property
    def en_pesos(self):
        return self.unidad == PESOS

    @property
    def pagado(self):
        # Sobre los pagos ya traídos, para no consultar de nuevo en cada fila.
        return sum((p.unidades for p in self.pagos.all()), Decimal(0))

    @property
    def saldo(self):
        return (self.cantidad - self.pagado).quantize(CENTAVO if self.en_pesos else FRACCION)


class Pago(DelEstudio):
    honorario = models.ForeignKey(Honorario, on_delete=models.CASCADE, related_name="pagos")
    fecha = models.DateField(default=timezone.localdate)
    pesos = models.DecimalField("importe en pesos", max_digits=14, decimal_places=2, validators=POSITIVO)
    # Cuánto de la deuda cancela, calculado al registrarlo: no cambia si sube el valor.
    unidades = models.DecimalField("cancela", max_digits=14, decimal_places=4)
    valor_usado = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, editable=False)
    medio = models.CharField(max_length=50, blank=True)
    notas = models.CharField(max_length=200, blank=True)
    # Solo si el honorario es de una causa: el archivo queda entre los de ella.
    comprobante = models.ForeignKey(
        "expedientes.Documento", null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        ordering = ["fecha", "pk"]

    def __str__(self):
        return f"Pago de $ {self.pesos} del {self.fecha:%d/%m/%Y}"


class Gasto(DelEstudio):
    """Plata de una causa aparte de los honorarios: lo que entrega el cliente para
    sellados, impuestos y demás, y lo que se paga con eso. Siempre en pesos."""

    class Tipo(models.TextChoices):
        RECIBIDO = "recibido", "Plata recibida del cliente"
        PAGADO = "pagado", "Gasto pagado"

    expediente = models.ForeignKey(
        "expedientes.Expediente", on_delete=models.PROTECT, related_name="gastos",
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.PAGADO)
    fecha = models.DateField(default=timezone.localdate)
    concepto = models.CharField("por qué o para qué trámite", max_length=200)
    pesos = models.DecimalField("importe en pesos", max_digits=14, decimal_places=2, validators=POSITIVO)
    persona = models.ForeignKey(
        "personas.Persona", null=True, blank=True, on_delete=models.PROTECT,
        related_name="gastos", verbose_name="quién pagó",
    )
    # La foto o el PDF queda además entre los archivos de la causa.
    comprobante = models.ForeignKey(
        "expedientes.Documento", null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        ordering = ["fecha", "pk"]
        verbose_name = "gasto de causa"
        verbose_name_plural = "gastos de causa"

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.concepto} ($ {self.pesos})"


def cuenta_de_gastos(gastos):
    """Recibido, pagado y saldo (negativo: el estudio puso plata de más)."""
    totales = {tipo: Decimal(0) for tipo in Gasto.Tipo.values}
    for gasto in gastos:
        totales[gasto.tipo] += gasto.pesos
    recibido, pagado = totales[Gasto.Tipo.RECIBIDO], totales[Gasto.Tipo.PAGADO]
    return {"recibido": recibido, "pagado": pagado, "saldo": recibido - pagado,
            "falta": max(pagado - recibido, Decimal(0))}


class ValorOficial(models.Model):
    """Valor publicado por la Corte (JUS de la SCBA, UMA de la CSJN). Es el mismo para todos
    los estudios y se actualiza solo (ver oficiales.py). Un estudio puede cargar otro valor
    propio para una fecha: ese tiene prioridad."""

    unidad = models.CharField(max_length=20)
    vigente_desde = models.DateField()
    pesos = models.DecimalField(max_digits=14, decimal_places=2, validators=POSITIVO)
    norma = models.CharField(max_length=200, blank=True)
    url = models.URLField(max_length=500, blank=True)
    cargado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["unidad", "-vigente_desde"]
        verbose_name = "valor oficial"
        verbose_name_plural = "valores oficiales"
        constraints = [
            models.UniqueConstraint(fields=["unidad", "vigente_desde"], name="valor_oficial_unico"),
        ]

    def __str__(self):
        return f"{self.unidad} $ {self.pesos} desde {self.vigente_desde:%d/%m/%Y}"


def valor_vigente(unidad, fecha):
    """El valor en pesos de la unidad a esa fecha, o None si no está cargado.

    Se usa el más reciente entre el oficial y el propio del estudio; a igual fecha, el propio.
    """
    if unidad == PESOS:
        return Decimal(1)
    propio = ValorUnidad.objects.filter(unidad=unidad, vigente_desde__lte=fecha).order_by(
        "-vigente_desde",
    ).first()
    oficial = ValorOficial.objects.filter(unidad=unidad, vigente_desde__lte=fecha).first()
    if propio and (not oficial or propio.vigente_desde >= oficial.vigente_desde):
        return propio.pesos
    return oficial.pesos if oficial else None


def convertir(pesos, valor):
    return (pesos / valor).quantize(FRACCION, rounding=ROUND_HALF_UP)


def a_pesos(unidades, valor):
    return (unidades * valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)
