from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Documento, Expediente, Movimiento, Parte


class ParteInline(admin.TabularInline):
    model = Parte
    extra = 0
    autocomplete_fields = ("persona",)


class MovimientoInline(admin.TabularInline):
    model = Movimiento
    extra = 0
    fields = ("fecha", "titulo", "palabras_clave", "descripcion")


class DocumentoInline(admin.TabularInline):
    """Documentos ya cargados. El archivo no se reemplaza: se sube uno nuevo."""

    model = Documento
    extra = 0
    fields = ("titulo", "descarga", "subido_por", "creado")
    readonly_fields = ("descarga", "subido_por", "creado")

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="archivo")
    def descarga(self, documento):
        url = reverse("descargar_documento", args=[documento.pk])
        return format_html('<a href="{}">{}</a>', url, documento.nombre_original)


class DocumentoNuevoInline(admin.TabularInline):
    model = Documento
    extra = 0
    fields = ("titulo", "archivo")
    verbose_name_plural = "agregar documentos"

    def get_queryset(self, request):
        return super().get_queryset(request).none()


@admin.register(Expediente)
class ExpedienteAdmin(admin.ModelAdmin):
    list_display = ("caratula", "numero", "fuero", "departamento_judicial", "estado", "responsable")
    list_filter = ("estado", "fuero", "responsable")
    search_fields = (
        "caratula", "numero", "juzgado",
        "partes__persona__apellido", "partes__persona__nombre",
    )
    inlines = [ParteInline, MovimientoInline, DocumentoInline, DocumentoNuevoInline]

    def save_formset(self, request, form, formset, change):
        campo_autor = {Movimiento: "cargado_por", Documento: "subido_por"}.get(formset.model)
        if campo_autor:
            for item in formset.forms:
                if item.instance.pk is None:
                    setattr(item.instance, campo_autor, request.user)
        super().save_formset(request, form, formset, change)
