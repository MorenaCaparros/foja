from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from auditoria import registro

from . import segundo_paso
from estudios.models import Membresia

from .models import Usuario


class MembresiaEnLinea(admin.TabularInline):
    model = Membresia
    extra = 0
    fields = ("estudio", "rol", "activa")


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    inlines = [MembresiaEnLinea]
    list_display = ("username", "first_name", "last_name", "is_active", "segundo_activo")
    actions = ["quitar_segundo_paso"]

    @admin.action(
        description="Quitar la verificación en dos pasos (perdió el teléfono)",
        permissions=["change"],
    )
    def quitar_segundo_paso(self, request, queryset):
        for usuario in queryset.filter(segundo_activo=True):
            segundo_paso.quitar(usuario)
            registro.anotar(
                "cambio", "usuarios.usuario",
                f"Verificación en dos pasos quitada: {usuario.username}", objeto_id=usuario.pk,
            )
        self.message_user(request, "Listo.")
