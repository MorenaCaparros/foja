from django.contrib import admin

from .models import Persona


@admin.register(Persona)
class PersonaAdmin(admin.ModelAdmin):
    list_display = ("__str__", "tipo", "dni", "cuit", "telefono", "email")
    list_filter = ("tipo",)
    search_fields = ("apellido", "nombre", "dni", "cuit", "email")
