from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from comun.vistas import formulario, ir_a, requiere
from modelos.relleno import a_html

from . import word
from .forms import (
    EscritoGuardarForm, EscritoNuevoForm, ImportarWordForm, MovimientoForm, ReemplazarConWordForm,
)
from .models import Escrito, Expediente, Movimiento, VersionEscrito


def vigentes():
    return Escrito.objects.filter(eliminado=None).select_related("expediente")


@requiere("expedientes.add_escrito", "expedientes.change_escrito")
def nuevo(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    escrito = Escrito(expediente=expediente, creado_por=request.user, modificado_por=request.user)
    return formulario(
        request, EscritoNuevoForm(request.POST or None, instance=escrito),
        titulo="Nuevo escrito", boton="Crear y escribir", exito="Escrito creado.",
        volver=lambda e: reverse("escrito_editar", args=[e.pk]),
    )


@requiere("expedientes.view_escrito")
def ver(request, pk):
    """Vista de lectura e impresión."""
    return render(request, "expedientes/escrito_ver.html", {
        "escrito": get_object_or_404(vigentes(), pk=pk),
    })


@requiere("expedientes.change_escrito")
def editar(request, pk):
    escrito = get_object_or_404(vigentes(), pk=pk)
    return render(request, "expedientes/escrito_editar.html", {
        "escrito": escrito, "form": EscritoNuevoForm(instance=escrito),
    })


def _rechazo(estado, mensaje):
    return JsonResponse({"error": mensaje}, status=estado)


@require_POST
@requiere("expedientes.change_escrito")
def guardar(request, pk):
    with transaction.atomic():
        # Se bloquea la fila para que dos guardados no se pisen.
        escrito = get_object_or_404(Escrito.objects.select_for_update(), pk=pk)
        if escrito.eliminado:
            return _rechazo(409, "Otra persona envió este escrito a la papelera.")
        version_actual = escrito.version
        anterior = escrito.instantanea()  # antes de que el formulario cambie el escrito
        form = EscritoGuardarForm(request.POST, instance=escrito)
        if not form.is_valid():
            errores = " ".join(e for lista in form.errors.values() for e in lista)
            campos = ", ".join(form.errors)
            return _rechazo(400, f"Revisá {campos}: {errores}")
        if form.cleaned_data["version"] != version_actual:
            return _rechazo(409, "Otra persona (u otra ventana) modificó este escrito.")
        VersionEscrito.antes_de_editar(anterior, form.cleaned_data["contenido"], request.user)
        escrito.contenido = form.cleaned_data["contenido"]
        escrito.html = form.cleaned_data["html"]
        escrito.version = version_actual + 1
        escrito.modificado_por = request.user
        form.save()
    return JsonResponse({"version": escrito.version})


@requiere("expedientes.view_escrito", "expedientes.add_movimiento")
def presentar(request, pk):
    """Suma a los movimientos un escrito ya presentado. El escrito queda como está."""
    with transaction.atomic():
        # Se bloquea la fila: un doble clic no lo carga dos veces.
        escrito = get_object_or_404(vigentes().select_for_update(of=("self",)), pk=pk)
        volver = reverse("ficha", args=[escrito.expediente_id])
        if escrito.movimientos.exists():
            messages.warning(request, "Ese escrito ya está en los movimientos.")
            return ir_a(request, volver)
        movimiento = Movimiento(
            expediente=escrito.expediente, escrito=escrito, cargado_por=request.user,
        )
        # El texto con sus renglones (escrito.texto va compactado, para buscar).
        texto = "".join(
            op["insert"] for op in escrito.contenido.get("ops", [])
            if isinstance(op.get("insert"), str)
        ).strip()
        form = MovimientoForm(request.POST or None, instance=movimiento, initial={
            "fecha": timezone.localdate(), "titulo": escrito.titulo,
            "descripcion": texto or escrito.titulo,
        })
        # Ya viene con título: sin foco, la lista de sugerencias no tapa el resto.
        del form.fields["titulo"].widget.attrs["autofocus"]
        form.fields["fecha"].help_text = "El día que lo presentaste."
        return formulario(
            request, form, titulo="Pasar a movimientos", boton="Pasar a movimientos",
            exito="Cargado en movimientos. El escrito sigue en Escritos.", volver=volver,
        )


@require_POST
@requiere("expedientes.add_escrito", "expedientes.change_escrito")
def copiar(request, pk):
    """Salida ante un conflicto: guarda el texto propio como un escrito aparte."""
    original = get_object_or_404(Escrito, pk=pk)
    copia = Escrito(
        expediente=original.expediente, creado_por=request.user, modificado_por=request.user,
    )
    datos = request.POST.copy()
    datos["version"] = 1
    datos["titulo"] = f"{datos.get('titulo', '')[:190]} (copia)"
    form = EscritoGuardarForm(datos, instance=copia)
    if not form.is_valid():
        return _rechazo(400, "No se pudo crear la copia. Revisá título y fecha.")
    copia.contenido = form.cleaned_data["contenido"]
    copia.html = form.cleaned_data["html"]
    form.save()
    return JsonResponse({"url": reverse("escrito_editar", args=[copia.pk])})


@requiere("expedientes.delete_escrito")
def borrar(request, pk):
    escrito = get_object_or_404(vigentes(), pk=pk)
    volver = reverse("ficha", args=[escrito.expediente_id])
    if request.method == "POST":
        # La versión sube para que una ventana abierta no pueda seguir guardando.
        escrito.eliminado = timezone.now()
        escrito.modificado_por = request.user
        escrito.version += 1
        escrito.save()
        messages.success(request, "El escrito está en la papelera. Se puede recuperar.")
        return ir_a(request, volver)
    plantilla = "_confirmar.html" if request.headers.get("HX-Request") else "confirmar.html"
    return render(request, plantilla, {
        "objeto": escrito, "titulo": "Enviar a la papelera", "volver": volver,
        "nota": "Se puede recuperar desde la papelera de la causa.",
    })


@requiere("expedientes.delete_escrito")
def papelera(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    return render(request, "expedientes/papelera.html", {
        "expediente": expediente,
        "escritos": expediente.escritos.exclude(eliminado=None).select_related("modificado_por")
        .order_by("-eliminado"),
    })


@require_POST
@requiere("expedientes.delete_escrito")
def recuperar(request, pk):
    escrito = get_object_or_404(Escrito.objects.exclude(eliminado=None), pk=pk)
    escrito.eliminado = None
    escrito.save()
    messages.success(request, "Escrito recuperado.")
    return ir_a(request, reverse("ficha", args=[escrito.expediente_id]))


@requiere("expedientes.view_escrito")
def historial(request, pk):
    escrito = get_object_or_404(vigentes(), pk=pk)
    return render(request, "expedientes/historial.html", {
        "escrito": escrito, "versiones": escrito.versiones.select_related("autor"),
    })


@requiere("expedientes.view_escrito")
def version(request, pk, version_pk):
    escrito = get_object_or_404(vigentes(), pk=pk)
    return render(request, "expedientes/version.html", {
        "escrito": escrito,
        "version": get_object_or_404(escrito.versiones.select_related("autor"), pk=version_pk),
    })


def _reemplazar(escrito, contenido, html, usuario, motivo):
    """Cambia todo el texto, apartando antes el actual. Se llama dentro de una transacción."""
    VersionEscrito.antes_de_reemplazar(escrito, motivo)
    escrito.contenido, escrito.html = contenido, html
    # Una ventana que lo tenga abierto ya no puede guardar encima.
    escrito.version += 1
    escrito.modificado_por = usuario
    escrito.save()
    return escrito


@require_POST
@requiere("expedientes.change_escrito")
def restaurar(request, pk, version_pk):
    with transaction.atomic():
        escrito = get_object_or_404(vigentes().select_for_update(of=("self",)), pk=pk)
        elegida = get_object_or_404(escrito.versiones, pk=version_pk)
        _reemplazar(
            escrito, elegida.contenido, elegida.html, request.user,
            VersionEscrito.Motivo.RESTAURAR,
        )
    messages.success(request, "Se recuperó esa versión. El texto anterior quedó en el historial.")
    return ir_a(request, reverse("escrito_editar", args=[escrito.pk]))


@requiere("expedientes.view_escrito")
def exportar(request, pk, version_pk=None):
    escrito = get_object_or_404(vigentes(), pk=pk)
    origen = escrito if version_pk is None else get_object_or_404(escrito.versiones, pk=version_pk)
    nombre = slugify(origen.titulo)[:80] or "escrito"
    if version_pk is not None:
        nombre += f"-version-{origen.numero}"
    respuesta = HttpResponse(
        word.a_docx(origen.contenido), content_type=f"{word.TIPOS}.document",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}.docx"'
    return respuesta


def _sin_demo():
    # La demo es pública: nadie tiene que subir ahí un escrito de verdad.
    if settings.LEX_DEMO:
        raise PermissionDenied


def _avisar(request, form):
    if form.avisos:
        messages.warning(
            request,
            "Revisá el texto: no se trajeron " + "; ".join(form.avisos)
            + ". Conservá el archivo original.",
        )


@requiere("expedientes.add_escrito", "expedientes.change_escrito")
def importar(request, pk):
    _sin_demo()
    expediente = get_object_or_404(Expediente, pk=pk)
    form = ImportarWordForm(request.POST or None, request.FILES or None)

    def crear(form):
        archivo = form.cleaned_data["archivo"]
        _avisar(request, form)
        return Escrito.objects.create(
            expediente=expediente,
            titulo=form.cleaned_data["titulo"] or Path(archivo.name).stem[:200],
            fecha=form.cleaned_data["fecha"], contenido=form.contenido,
            html=a_html(form.contenido), creado_por=request.user, modificado_por=request.user,
        )

    return formulario(
        request, form, titulo="Traer un Word", boton="Importar", exito="Escrito importado.",
        guardar=crear, volver=lambda e: reverse("escrito_editar", args=[e.pk]),
    )


@requiere("expedientes.change_escrito")
def reemplazar(request, pk):
    _sin_demo()
    get_object_or_404(vigentes(), pk=pk)
    form = ReemplazarConWordForm(request.POST or None, request.FILES or None)

    def cambiar_texto(form):
        _avisar(request, form)
        actual = vigentes().select_for_update(of=("self",)).get(pk=pk)
        return _reemplazar(
            actual, form.contenido, a_html(form.contenido), request.user,
            VersionEscrito.Motivo.WORD,
        )

    return formulario(
        request, form, titulo="Reemplazar el texto con un Word", boton="Reemplazar",
        exito="Texto reemplazado. El anterior quedó en el historial.", guardar=cambiar_texto,
        volver=lambda e: reverse("escrito_editar", args=[e.pk]),
    )
