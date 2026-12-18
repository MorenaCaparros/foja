from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from caducidad import calculo
from comun.vistas import confirmar_borrado, es_htmx, formulario, requiere
from honorarios.models import cuenta_de_gastos
from honorarios.views import resumir

from . import linea_de_tiempo
from .busqueda import buscar
from .forms import (
    DocumentoForm, ExpedienteForm, MovimientoForm, ParteForm, PegarMevForm, SubirArchivosForm,
)
from .models import Documento, Expediente, Movimiento, Parte

POR_PAGINA = 50


def url_ficha(expediente_id):
    return reverse("ficha", args=[expediente_id])


@requiere()
def organismos_json(request):
    """Catálogo de departamentos y juzgados para los buscadores (igual para todos los estudios)."""
    from django.http import JsonResponse

    from . import organismos

    respuesta = JsonResponse(organismos.para_elegir())
    respuesta["Cache-Control"] = "private, max-age=86400"
    return respuesta


@requiere("expedientes.view_expediente")
def lista(request):
    filtros = {
        "q": request.GET.get("q", "").strip(),
        "fuero": request.GET.get("fuero", ""),
        "estado": request.GET.get("estado", ""),
        "orden": request.GET.get("orden", "caratula"),
        "departamento": request.GET.get("departamento", "").strip(),
        "juzgado": request.GET.get("juzgado", "").strip(),
    }
    causas = buscar(filtros["q"], filtros["fuero"], filtros["estado"], filtros["orden"])
    if filtros["departamento"]:
        causas = causas.filter(departamento_judicial__iexact=filtros["departamento"])
    if filtros["juzgado"]:
        causas = causas.filter(juzgado__icontains=filtros["juzgado"])
    causas = causas.prefetch_related(Prefetch("partes", Parte.objects.select_related("persona")))
    pagina = Paginator(causas, POR_PAGINA).get_page(request.GET.get("pagina"))
    for causa in pagina:
        causa.contrarias = [p.persona for p in causa.partes.all() if p.rol == Parte.Rol.CONTRARIO]
    plantilla = "expedientes/_resultados.html" if es_htmx(request) else "expedientes/lista.html"
    return render(request, plantilla, {
        "pagina": pagina, "filtros": filtros,
        "parametros": urlencode({k: v for k, v in filtros.items() if v}),
        "fueros": Expediente.Fuero.choices, "estados": Expediente.Estado.choices,
        "departamentos": _departamentos_para_filtrar(),
    })


def _departamentos_para_filtrar():
    """Los del catálogo más los que el estudio escribió a mano."""
    from . import organismos

    propios = Expediente.objects.exclude(departamento_judicial="").values_list("departamento_judicial", flat=True)
    return sorted({*organismos.departamentos(), *propios}, key=str.casefold)


@requiere("expedientes.view_expediente")
def ficha(request, pk):
    expediente = get_object_or_404(Expediente.objects.select_related("responsable"), pk=pk)
    # El orden elegido queda recordado. Por defecto, de lo más viejo a lo más nuevo.
    if request.GET.get("orden") in ("asc", "desc"):
        request.session["orden_ficha"] = request.GET["orden"]
    orden = request.session.get("orden_ficha", "asc")
    tipo = request.GET.get("tipo", "")
    if tipo not in linea_de_tiempo.TIPOS:
        tipo = ""
    controles = []
    if request.user.has_perm("caducidad.view_control"):
        controles = calculo.evaluar(expediente.controles.all())
    honorarios = []
    if request.user.has_perm("honorarios.view_honorario"):
        honorarios = resumir(expediente.honorarios.all())[0]
    gastos = []
    if request.user.has_perm("honorarios.view_gasto"):
        gastos = list(expediente.gastos.select_related("persona"))
    return render(request, "expedientes/ficha.html", {
        "gastos": gastos, "cuenta": cuenta_de_gastos(gastos),
        "caducidad_urgente": any(c.resultado.urgente for c in controles),
        "expediente": expediente, "controles": controles, "honorarios": honorarios,
        "partes": expediente.partes.select_related("persona").order_by("rol", "persona__busqueda"),
        "items": linea_de_tiempo.armar(expediente, request.user, tipo, orden == "desc"),
        "escritos": expediente.escritos.filter(eliminado__isnull=True)
            .select_related("modificado_por").order_by("-modificado")[:6]
            if request.user.has_perm("expedientes.view_escrito") else [],
        "tipos": linea_de_tiempo.TIPOS, "tipo": tipo, "orden": orden,
    })


@requiere("expedientes.add_expediente")
def expediente_nuevo(request):
    form = ExpedienteForm(
        request.POST or None,
        initial={"responsable": request.user, "fecha_inicio": timezone.localdate()},
    )
    return formulario(
        request, form, titulo="Nueva causa", exito="Causa creada.",
        volver=lambda expediente: url_ficha(expediente.pk),
    )


@requiere("expedientes.change_expediente")
def expediente_editar(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    return formulario(
        request, ExpedienteForm(request.POST or None, instance=expediente),
        titulo="Editar causa", exito="Cambios guardados.", volver=url_ficha(pk),
    )


@requiere("expedientes.add_parte")
def parte_nueva(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    form = ParteForm(
        request.POST or None, expediente=expediente,
        puede_crear=request.user.has_perm("personas.add_persona"),
    )
    plantilla = "expedientes/_campos_parte.html"
    form.plantilla_campos = plantilla
    return formulario(
        request, form, titulo="Agregar parte", exito="Parte agregada.", volver=url_ficha(pk),
    )


@requiere("expedientes.delete_parte")
def parte_borrar(request, pk):
    parte = get_object_or_404(Parte.objects.select_related("persona"), pk=pk)
    return confirmar_borrado(
        request, parte, titulo="Quitar de la causa",
        exito="Se quitó de la causa. La persona sigue cargada.",
        volver=url_ficha(parte.expediente_id),
    )


@requiere("expedientes.add_movimiento")
def movimiento_nuevo(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    form = MovimientoForm(
        request.POST or None, initial={"fecha": timezone.localdate()},
        instance=Movimiento(expediente=expediente, cargado_por=request.user),
    )
    return formulario(
        request, form, titulo="Nuevo movimiento", exito="Movimiento cargado.",
        volver=url_ficha(pk),
    )


@requiere("expedientes.add_movimiento")
def movimiento_pegar(request, pk):
    """Carga una actuación copiada a mano. El sistema no entra a la MEV."""
    expediente = get_object_or_404(Expediente, pk=pk)
    form = PegarMevForm(
        request.POST or None,
        instance=Movimiento(expediente=expediente, cargado_por=request.user),
    )
    return formulario(
        request, form, titulo="Pegar desde la MEV", exito="Actuación cargada.",
        volver=url_ficha(pk),
    )


@requiere("expedientes.change_movimiento")
def movimiento_editar(request, pk):
    movimiento = get_object_or_404(Movimiento, pk=pk)
    return formulario(
        request, MovimientoForm(request.POST or None, instance=movimiento),
        titulo="Editar movimiento", exito="Cambios guardados.",
        volver=url_ficha(movimiento.expediente_id),
    )


@requiere("expedientes.delete_movimiento")
def movimiento_borrar(request, pk):
    movimiento = get_object_or_404(Movimiento, pk=pk)
    return confirmar_borrado(
        request, movimiento, titulo="Borrar movimiento", exito="Movimiento borrado.",
        volver=url_ficha(movimiento.expediente_id),
    )


@requiere("expedientes.add_documento")
def documento_subir(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    form = SubirArchivosForm(
        request.POST or None, request.FILES or None,
        expediente=expediente, usuario=request.user,
    )
    return formulario(
        request, form, titulo="Subir archivos", exito="Archivos guardados.",
        volver=url_ficha(pk), boton="Subir",
    )


@requiere("expedientes.change_documento")
def documento_editar(request, pk):
    documento = get_object_or_404(Documento, pk=pk)
    return formulario(
        request, DocumentoForm(request.POST or None, instance=documento),
        titulo="Editar archivo", exito="Cambios guardados.",
        volver=url_ficha(documento.expediente_id),
    )


@requiere("expedientes.delete_documento")
def documento_borrar(request, pk):
    documento = get_object_or_404(Documento, pk=pk)
    return confirmar_borrado(
        request, documento, titulo="Borrar archivo", exito="Archivo borrado.",
        volver=url_ficha(documento.expediente_id),
    )


@requiere("expedientes.view_documento")
def descargar_documento(request, pk):
    """Única vía para bajar adjuntos: la carpeta media no se publica."""
    documento = get_object_or_404(Documento, pk=pk)
    try:
        archivo = documento.archivo.open("rb")
    except FileNotFoundError:
        messages.error(request, "Ese archivo ya no está disponible (se borró del Drive o se desconectó la cuenta).")
        return redirect("ficha", documento.expediente_id)
    return FileResponse(archivo, as_attachment=True, filename=documento.nombre_original)
