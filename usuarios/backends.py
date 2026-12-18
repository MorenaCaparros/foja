from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from . import frenos
from .permisos import permisos_del_rol

# En la demo pública no se suben archivos: evita que entren documentos reales.
VEDADOS_EN_DEMO = {"expedientes.add_documento"}


class RolBackend(ModelBackend):
    """Suma los permisos del rol a los asignados a mano o por grupos."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if frenos.frenado(request, username):
            raise PermissionDenied  # ni la clave correcta entra hasta que pase la espera
        return super().authenticate(request, username=username, password=password, **kwargs)

    def get_group_permissions(self, user_obj, obj=None):
        permisos = super().get_group_permissions(user_obj, obj)
        if not user_obj.is_active or user_obj.is_anonymous or obj is not None:
            return permisos
        permisos = permisos | permisos_del_rol(user_obj.rol)
        return permisos - VEDADOS_EN_DEMO if settings.LEX_DEMO else permisos
