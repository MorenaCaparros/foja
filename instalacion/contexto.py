from django.conf import settings

from .permisos import en_esta_pc


def instalacion(request):
    usuario = getattr(request, "user", None)
    return {
        "puede_configurar_pc": bool(
            settings.LEX_INSTALADO and usuario and usuario.is_superuser and en_esta_pc(request)
        ),
    }
