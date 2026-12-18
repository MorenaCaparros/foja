from django.contrib import admin, messages

from . import miembros
from .models import Estudio, PedidoDeBaja


class SoloSoporte:
    """Solo para quien administra la plataforma (superusuario), nunca para un estudio."""

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Estudio)
class EstudioAdmin(SoloSoporte, admin.ModelAdmin):
    list_display = ("nombre", "tipo", "baja_de_admin", "creado")
    search_fields = ("nombre",)


@admin.register(PedidoDeBaja)
class PedidoParaSoporteAdmin(SoloSoporte, admin.ModelAdmin):
    """Pedidos para sacar a un admin que decide soporte (estudios con dos admins, o que lo eligieron)."""

    list_display = ("estudio", "persona", "pedido_por", "creado", "estado")
    readonly_fields = ("estudio", "persona", "pedido_por", "creado", "confirmado_por", "resuelto", "anulado")
    fields = readonly_fields
    actions = ["aprobar", "rechazar"]

    def get_queryset(self, request):
        return PedidoDeBaja.todos.filter(para_soporte=True).select_related("estudio", "persona", "pedido_por")

    @admin.display(description="estado")
    def estado(self, pedido):
        if pedido.anulado:
            return "Rechazado o anulado"
        if pedido.resuelto:
            return "Resuelto"
        return "Pendiente"

    def _resolver(self, request, queryset, funcion, hecho):
        for pedido in queryset:
            try:
                funcion(pedido, request.user)
            except miembros.NoSePuede as error:
                self.message_user(request, f"{pedido.estudio}: {error}", messages.ERROR)
            else:
                self.message_user(request, f"{pedido.estudio}: {hecho}.")

    @admin.action(description="Aprobar: sacar a esa persona del estudio")
    def aprobar(self, request, queryset):
        self._resolver(request, queryset, miembros.confirmar_baja, "aprobado")

    @admin.action(description="Rechazar el pedido")
    def rechazar(self, request, queryset):
        self._resolver(request, queryset, miembros.anular_baja, "rechazado")
