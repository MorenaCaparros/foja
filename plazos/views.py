from itertools import groupby
from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.vistas import confirmar_borrado, formulario, requiere
from expedientes.models import Expediente

from . import calculo
from .forms import AtrasForm, EntreForm, PlazoForm, VencimientoForm
from .models import Plazo

MODOS = {
    "vencimiento": ("Cuándo vence", VencimientoForm, "fecha"),
    "atras": ("Contar hacia atrás", AtrasForm, "fecha"),
    "entre": ("Días entre dos fechas", EntreForm, "desde"),
}


@requiere("plazos.view_plazo")
def calculadora(request):
    modo = request.GET.get("modo")
    modo = modo if modo in MODOS else "vencimiento"
    _, clase, marca = MODOS[modo]
    causa = _causa(request)
    inicial = {"notificacion": "electronica"}
    if causa:
        inicial["departamento"] = causa.departamento_judicial
    # Se calcula por la dirección: así el resultado se puede guardar o compartir.
    form = clase(request.GET if marca in request.GET else None, initial=inicial)
    contexto = {
        "modos": {clave: valor[0] for clave, valor in MODOS.items()},
        "modo": modo, "form": form, "causa": causa,
    }
    if form.is_bound and form.is_valid():
        contexto.update(CALCULOS[modo](form.cleaned_data, causa))
    return render(request, "plazos/calculadora.html", contexto)


def _causa(request):
    pk = request.GET.get("causa", "")
    if not (pk.isdigit() and request.user.has_perm("expedientes.view_expediente")):
        return None
    return Expediente.objects.filter(pk=pk).first()


def _agendar(causa, fecha, titulo, notas):
    """Dirección del alta en la agenda, con lo calculado ya cargado."""
    datos = urlencode({"fecha": fecha.isoformat(), "titulo": titulo[:200], "notas": notas})
    ruta = reverse("evento_nuevo", args=[causa.pk]) if causa else reverse("agendar")
    return f"{ruta}?{datos}"


def _vencimiento(datos, causa):
    resultado = calculo.vencimiento(
        datos["fecha"], datos["dias"], calculo.Calendario(datos["departamento"]),
        tipo=datos["notificacion"], unidad=datos["unidad"],
        kilometros=datos["kilometros"] or 0,
    )
    plazo = datos["plazo"]
    # Si se cambiaron los días, ya no es el plazo elegido.
    if plazo and plazo.dias != datos["dias"]:
        resultado.avisos.insert(
            0, f"Se calcularon {datos['dias']} días; «{plazo.nombre}» figura con {plazo.dias}.",
        )
    if plazo and not plazo.validado_el:
        resultado.avisos.insert(0, "Este plazo todavía no fue validado por un abogado o abogada.")
    if causa and causa.fuero == Expediente.Fuero.PENAL:
        resultado.avisos.insert(
            0, "La calculadora no contempla las reglas del proceso penal.",
        )
    elif causa and causa.fuero == Expediente.Fuero.CONTENCIOSO:
        resultado.avisos.insert(
            0, "El contencioso administrativo tiene código propio (ley 12008): verificar.",
        )

    habiles = datos["unidad"] == calculo.HABIL
    clase = "días hábiles" if habiles else "días corridos"
    lineas = [
        f"{'Disponible' if datos['notificacion'] == 'electronica' else 'Fecha cargada'}: "
        f"{calculo.larga(resultado.ingresada)}",
        f"Notificada: {calculo.larga(resultado.notificada)}",
        f"Plazo: {resultado.dias} {clase}"
        + (f" + {resultado.distancia} por distancia" if resultado.distancia else ""),
        f"Vence: {calculo.larga(resultado.vence)}",
    ]
    if resultado.gracia:
        lineas.append(f"Día de gracia: {calculo.larga(resultado.gracia)}")
    if datos["departamento"]:
        lineas.append(f"Departamento judicial: {datos['departamento']}")
    if plazo:
        lineas.append(f"Acto: {plazo.nombre}. {plazo.norma}".strip())
    lineas.append("Calculado por el sistema: verificar.")
    if resultado.avisos:
        lineas.append(f"Con {len(resultado.avisos)} aviso(s) al calcular.")
    resumen = "\n".join(lineas)
    titulo = f"Vence: {plazo.nombre}" if plazo else f"Vence plazo de {resultado.dias} {clase}"
    return {
        "resultado": resultado, "plazo": plazo, "habiles": habiles,
        "calendario": calculo.meses(resultado.detalle), "detalle": resultado.detalle,
        "avisos": resultado.avisos,
        "resumen": f"{causa}\n{resumen}" if causa else resumen,
        "agendar": _agendar(causa, resultado.vence, titulo, resumen),
    }


def _atras(datos, causa):
    fecha, detalle, avisos = calculo.hacia_atras(
        datos["fecha"], datos["dias"], calculo.Calendario(datos["departamento"]),
    )
    resumen = (
        f"{datos['dias']} día(s) hábil(es) antes del {calculo.larga(datos['fecha'])}: "
        f"{calculo.larga(fecha)}\nCalculado por el sistema: verificar."
    )
    return {
        "atras": fecha, "detalle": detalle, "calendario": calculo.meses(detalle),
        "avisos": avisos, "resumen": resumen,
        "agendar": _agendar(causa, fecha, f"Antes del {datos['fecha']:%d/%m/%Y}", resumen),
    }


def _entre(datos, causa):
    cuenta = calculo.entre(
        datos["desde"], datos["hasta"], calculo.Calendario(datos["departamento"]),
    )
    return {
        "cuenta": cuenta, "detalle": cuenta["detalle"], "avisos": cuenta["avisos"],
        "calendario": calculo.meses(cuenta["detalle"]),
        "resumen": (
            f"Entre el {datos['desde']:%d/%m/%Y} y el {datos['hasta']:%d/%m/%Y}: "
            f"{cuenta['habiles']} días hábiles, {cuenta['corridos']} corridos."
        ),
    }


CALCULOS = {"vencimiento": _vencimiento, "atras": _atras, "entre": _entre}


@requiere("plazos.view_plazo")
def frecuentes(request):
    return render(request, "plazos/frecuentes.html", {
        "grupos": [
            (Plazo.Fuero(fuero).label, list(lista))
            for fuero, lista in groupby(
                Plazo.objects.select_related("validado_por"), key=lambda p: p.fuero,
            )
        ],
    })


@requiere("plazos.add_plazo")
def nuevo(request):
    return formulario(
        request, PlazoForm(request.POST or None), titulo="Nuevo plazo",
        exito="Plazo creado. Falta validarlo.", volver=reverse("plazos_frecuentes"),
    )


@requiere("plazos.change_plazo")
def editar(request, pk):
    plazo = get_object_or_404(Plazo, pk=pk)
    return formulario(
        request, PlazoForm(request.POST or None, instance=plazo), titulo="Editar plazo",
        exito="Cambios guardados.", volver=reverse("plazos_frecuentes"),
    )


@require_POST
@requiere("plazos.change_plazo")
def validar(request, pk=None):
    """Un plazo, o los elegidos con "Seleccionar todos"."""
    ids = [pk] if pk else request.POST.getlist("ids")
    plazos = Plazo.objects.filter(pk__in=[i for i in map(str, ids) if i.isdigit()], validado_el=None)
    if pk:
        get_object_or_404(Plazo, pk=pk)
    # Solo quien ejerce la abogacía puede dar por bueno un plazo.
    if request.user.rol not in ("admin", "abogado"):
        messages.error(request, "La validación la hace un abogado o abogada.")
    elif not plazos.exists():
        messages.info(request, "No elegiste ningún plazo sin validar.")
    else:
        cantidad = plazos.update(validado_por=request.user, validado_el=timezone.localdate())
        messages.success(request, "Plazo validado." if cantidad == 1 else f"{cantidad} plazos validados.")
    return redirect("plazos_frecuentes")


@requiere("plazos.delete_plazo")
def borrar(request, pk):
    plazo = get_object_or_404(Plazo, pk=pk)
    return confirmar_borrado(
        request, plazo, titulo="Borrar plazo", exito="Plazo borrado.",
        volver=reverse("plazos_frecuentes"),
    )
