from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from comun.vistas import requiere
from expedientes.models import Escrito, Expediente
from modelos.relleno import a_html

from . import calculo
from .forms import LiquidacionForm

PENDIENTE = (
    "No incluye intereses ni actualización (art. 276 LCT; para juicios en trámite, art. 55 "
    "de la ley 27.802), retenciones, multas, indemnizaciones agravadas ni regímenes especiales."
)


@requiere()
def calcular(request):
    causa = _causa(request)
    form = LiquidacionForm(request.POST or None)
    contexto = {
        "form": form, "causa": causa, "pendiente": PENDIENTE,
        "puede_guardar": causa and request.user.has_perms(
            ["expedientes.add_escrito", "expedientes.change_escrito"],
        ),
    }
    if request.method == "POST" and form.is_valid():
        datos = form.para_calcular()
        resultado = calculo.liquidar(datos)
        renglones = _renglones(datos, resultado)
        if "guardar" in request.POST:
            if not contexto["puede_guardar"]:
                raise PermissionDenied
            return _guardar(request, causa, datos, renglones)
        resumen = "\n".join(texto for texto, _ in renglones)
        contexto.update(
            resultado=resultado, datos=datos,
            motivo=dict(calculo.MOTIVOS)[datos.motivo],
            grupos=[
                (nombre, [(r, calculo.pesos(r.importe)) for r in rubros], calculo.pesos(parcial))
                for nombre, rubros, parcial in resultado.grupos
            ],
            total=calculo.pesos(resultado.total),
            resumen=f"{causa}\n{resumen}" if causa else resumen,
        )
    return render(request, "liquidaciones/calculadora.html", contexto)


def _causa(request):
    pk = request.GET.get("causa", "")
    if not (pk.isdigit() and request.user.has_perm("expedientes.view_expediente")):
        return None
    return Expediente.objects.filter(pk=pk).first()


def _renglones(datos, resultado):
    """La liquidación en texto, como [(renglón, es título)]."""
    pesos = calculo.pesos
    salida = [
        (f"Motivo: {dict(calculo.MOTIVOS)[datos.motivo]}", False),
        (f"Ingreso: {datos.ingreso:%d/%m/%Y} · Egreso: {datos.egreso:%d/%m/%Y}", False),
        (f"Antigüedad: {resultado.antiguedad}", False),
        (f"Último sueldo: {pesos(datos.sueldo)}", False),
    ]
    for etiqueta, valor in (
        ("Mejor remuneración", datos.mejor_remuneracion),
        ("Mejor sueldo del semestre", datos.mejor_semestre),
        ("Tope del convenio", datos.tope),
    ):
        if valor:
            salida.append((f"{etiqueta}: {pesos(valor)}", False))
    for nombre, rubros, parcial in resultado.grupos:
        salida.append((nombre, True))
        salida += [(f"{r.concepto}: {pesos(r.importe)} [{r.formula}]", False) for r in rubros]
        salida.append((f"Subtotal: {pesos(parcial)}", False))
    salida.append((f"TOTAL: {pesos(resultado.total)}", True))
    salida.append(("Para revisar", True))
    salida += [(aviso, False) for aviso in [*resultado.avisos, PENDIENTE]]
    salida.append(("Calculado por el sistema, sin validar: controlar antes de usar.", False))
    return salida


def _guardar(request, causa, datos, renglones):
    """Queda en la causa como un escrito: se puede corregir, imprimir y bajar a Word."""
    operaciones = []
    for texto, es_titulo in renglones:
        operaciones.append({"insert": texto})
        operaciones.append(
            {"insert": "\n", **({"attributes": {"header": 3}} if es_titulo else {})}
        )
    contenido = {"ops": operaciones}
    escrito = Escrito.objects.create(
        expediente=causa, titulo=f"Liquidación al {datos.egreso:%d/%m/%Y}",
        contenido=contenido, html=a_html(contenido),
        creado_por=request.user, modificado_por=request.user,
    )
    messages.success(request, "Liquidación guardada como escrito de la causa.")
    return redirect("escrito_ver", pk=escrito.pk)
