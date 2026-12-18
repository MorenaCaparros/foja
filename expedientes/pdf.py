"""Unir archivos PDF de una causa o sacar algunas páginas. No cambia los originales."""

import io
import re

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from pypdf import PdfReader, PdfWriter

from comun.vistas import requiere

from drive import servicio as servicio_drive
from .models import Documento, Expediente, validar_tamano

MAXIMO_PAGINAS = 3000


class ProblemaConElPdf(Exception):
    pass


def abrir(documento):
    try:
        with documento.archivo.open("rb") as archivo:
            lector = PdfReader(io.BytesIO(archivo.read()))
        # Muchos PDF están "cifrados" sin clave, solo para limitar la edición.
        if lector.is_encrypted and not lector.decrypt(""):
            raise ProblemaConElPdf(f"«{documento.titulo}» está protegido con clave.")
        len(lector.pages)
    except ProblemaConElPdf:
        raise
    except FileNotFoundError:
        raise ProblemaConElPdf(f"«{documento.titulo}» no está en el disco.")
    except Exception:  # un archivo dañado puede fallar de muchas maneras
        raise ProblemaConElPdf(f"No se pudo leer «{documento.titulo}»: puede estar dañado.")
    return lector


def leer_paginas(texto, total):
    """'1-3, 5' -> [0, 1, 2, 4]. Respeta el orden escrito."""
    paginas = []
    for tramo in texto.replace(" ", "").split(","):
        if not tramo:
            continue
        partes = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", tramo)
        if not partes:
            raise ProblemaConElPdf("Escribí las páginas como «1-3, 5».")
        desde = int(partes[1])
        hasta = int(partes[2] or desde)
        if not 1 <= desde <= hasta <= total:
            raise ProblemaConElPdf(f"«{tramo}» no existe: el archivo tiene {total} página(s).")
        paginas += range(desde - 1, hasta)
        if len(paginas) > MAXIMO_PAGINAS:
            break
    if not paginas:
        raise ProblemaConElPdf("Escribí las páginas como «1-3, 5».")
    if len(paginas) > MAXIMO_PAGINAS:
        raise ProblemaConElPdf(f"Son demasiadas páginas (máximo {MAXIMO_PAGINAS}).")
    return paginas


def armar(seleccion):
    """Un PDF nuevo a partir de [(lector, páginas o None para todas)]."""
    salida = PdfWriter()
    try:
        total = 0
        for lector, paginas in seleccion:
            total += len(lector.pages) if paginas is None else len(paginas)
            if total > MAXIMO_PAGINAS:
                raise ProblemaConElPdf(f"Son demasiadas páginas (máximo {MAXIMO_PAGINAS}).")
            if paginas is None:
                salida.append(lector)
            else:
                salida.append(lector, pages=paginas)
        buffer = io.BytesIO()
        salida.write(buffer)
    except ProblemaConElPdf:
        raise
    except Exception:
        raise ProblemaConElPdf("No se pudo armar el PDF con esos archivos.")
    return buffer.getvalue()


def _pdfs(expediente):
    return [
        d for d in expediente.documentos.order_by("fecha", "pk")
        if d.archivo.name.lower().endswith(".pdf")
    ]


class SalidaForm(forms.Form):
    titulo = forms.CharField(label="Nombre del archivo nuevo", max_length=150)


def _pedido_de_union(request, documentos):
    elegidos = []
    for posicion, documento in enumerate(documentos):
        orden = request.POST.get(f"orden-{documento.pk}", "").strip()
        if not orden:
            continue
        if not (orden.isascii() and orden.isdigit() and len(orden) <= 4):
            raise ProblemaConElPdf("El orden se escribe con números: 1, 2, 3…")
        elegidos.append((int(orden), posicion, documento))
    if len(elegidos) < 2:
        raise ProblemaConElPdf("Numerá al menos dos archivos para unirlos.")
    return [(abrir(documento), None) for _, _, documento in sorted(elegidos, key=lambda e: e[:2])]


def _pedido_de_paginas(request, documentos):
    elegido = request.POST.get("documento", "")
    documento = next((d for d in documentos if str(d.pk) == elegido), None)
    if not documento:
        raise ProblemaConElPdf("Elegí un archivo.")
    lector = abrir(documento)
    return [(lector, leer_paginas(request.POST.get("paginas", ""), len(lector.pages)))]


@requiere("expedientes.view_documento", "expedientes.view_expediente")
def herramientas(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    documentos = _pdfs(expediente)
    puede_guardar = request.user.has_perm("expedientes.add_documento")
    error, form = "", SalidaForm(request.POST or None)
    accion = request.POST.get("accion")
    if request.method == "POST" and accion in ("unir", "paginas"):
        guardar = request.POST.get("destino") == "causa"
        if guardar and not puede_guardar:
            raise PermissionDenied
        if form.is_valid():
            try:
                pedido = _pedido_de_union if accion == "unir" else _pedido_de_paginas
                contenido = armar(pedido(request, documentos))
                titulo = form.cleaned_data["titulo"]
                nombre = f"{slugify(titulo)[:80] or 'documento'}.pdf"
                if not guardar:
                    respuesta = HttpResponse(contenido, content_type="application/pdf")
                    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
                    return respuesta
                archivo = ContentFile(contenido, name=nombre)
                try:
                    validar_tamano(archivo)
                except forms.ValidationError as problema:
                    raise ProblemaConElPdf(" ".join(problema.messages))
                try:
                    servicio_drive.revisar_antes(archivo.size)
                    Documento.objects.create(
                        expediente=expediente, titulo=titulo, archivo=archivo,
                        subido_por=request.user,
                    )
                except servicio_drive.ErrorDrive as problema:
                    raise ProblemaConElPdf(" ".join(problema.messages))
                messages.success(request, "Archivo nuevo guardado en la causa.")
                return redirect("ficha", pk=expediente.pk)
            except ProblemaConElPdf as problema:
                error = str(problema)
        else:
            error = "Escribí el nombre del archivo nuevo."
    return render(request, "expedientes/pdf.html", {
        "expediente": expediente, "documentos": documentos, "error": error,
        "puede_guardar": puede_guardar, "enviado": request.POST,
        "filas": [(d, request.POST.get(f"orden-{d.pk}", "")) for d in documentos],
    })
