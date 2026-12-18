from django.contrib import admin

from .models import DiaInhabil, Evento


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "hora", "tipo", "titulo", "expediente", "responsable", "cumplido")
    list_filter = ("cumplido", "tipo", "responsable")
    search_fields = ("titulo", "expediente__caratula", "expediente__numero")
    date_hierarchy = "fecha"
    autocomplete_fields = ("expediente",)


@admin.register(DiaInhabil)
class DiaInhabilAdmin(admin.ModelAdmin):
    list_display = ("motivo", "tipo", "desde", "hasta", "departamento_judicial", "a_confirmar", "origen")
    list_filter = ("tipo", "a_confirmar", "departamento_judicial")
