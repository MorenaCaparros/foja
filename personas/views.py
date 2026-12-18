from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode

from comun.texto import normalizar
from comun.vistas import confirmar_borrado, es_htmx, formulario, requiere

from .forms import ArchivoPersonaForm, PersonaForm
from .models import ArchivoPersona, Persona


def filtrar(texto):
    personas = Persona.objects.all()
    for palabra in normalizar(texto).split():
        personas = personas.filter(busqueda__contains=palabra)
    return personas.order_by("busqueda", "pk")


@requiere("personas.view_persona")
def lista(request):
    q = request.GET.get("q", "").strip()
    pagina = Paginator(filtrar(q), 50).get_page(request.GET.get("pagina"))
    plantilla = "personas/_resultados.html" if es_htmx(request) else "personas/lista.html"
    return render(request, plantilla, {
        "pagina": pagina, "q": q, "parametros": urlencode({"q": q} if q else {}),
    })


@requiere("personas.view_persona")
def elegir(request):
    """Resultados cortos para elegir una persona al agregar una parte."""
    q = request.GET.get("buscar", "").strip()
    return render(request, "personas/_elegir.html", {
        "personas": filtrar(q)[:8] if q else [], "q": q,
    })


@requiere("personas.view_persona")
def ficha(request, pk):
    persona = get_object_or_404(Persona, pk=pk)
    participaciones = []
    if request.user.has_perm("expedientes.view_expediente"):
        participaciones = persona.participaciones.select_related("expediente").order_by(
            "expediente__caratula_busqueda",
        )
    return render(request, "personas/ficha.html", {
        "persona": persona, "participaciones": participaciones,
        "archivos": persona.archivos.select_related("subido_por"),
    })


@requiere("personas.add_persona")
def nueva(request):
    return formulario(
        request, PersonaForm(request.POST or None), titulo="Nueva persona",
        exito="Persona creada.", volver=lambda p: reverse("persona", args=[p.pk]),
    )


@requiere("personas.change_persona")
def editar(request, pk):
    persona = get_object_or_404(Persona, pk=pk)
    return formulario(
        request, PersonaForm(request.POST or None, instance=persona), titulo="Editar persona",
        exito="Cambios guardados.", volver=reverse("persona", args=[pk]),
    )


@requiere("personas.change_persona")
def archivo_subir(request, pk):
    if settings.LEX_DEMO:
        raise PermissionDenied  # la demo es pública: nadie tiene que subir ahí un DNI real
    persona = get_object_or_404(Persona, pk=pk)
    form = ArchivoPersonaForm(
        request.POST or None, request.FILES or None, persona=persona, usuario=request.user,
    )
    return formulario(
        request, form, titulo=f"Subir un archivo de {persona}", exito="Archivo guardado.",
        volver=reverse("persona", args=[pk]), boton="Subir",
    )


@requiere("personas.view_persona")
def archivo_descargar(request, pk):
    archivo = get_object_or_404(ArchivoPersona, pk=pk)
    try:
        contenido = archivo.archivo.open("rb")
    except FileNotFoundError:
        messages.error(request, "Ese archivo ya no está disponible (se borró del Drive o se desconectó la cuenta).")
        return redirect("persona", archivo.persona_id)
    return FileResponse(contenido, as_attachment=True, filename=archivo.nombre_original)


@requiere("personas.change_persona")
def archivo_borrar(request, pk):
    archivo = get_object_or_404(ArchivoPersona, pk=pk)
    return confirmar_borrado(
        request, archivo, titulo="Borrar archivo", exito="Archivo borrado (queda 30 días en la papelera del Drive).",
        volver=reverse("persona", args=[archivo.persona_id]),
    )
