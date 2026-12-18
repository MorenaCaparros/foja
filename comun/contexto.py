from email.utils import parseaddr

from django.conf import settings

from usuarios import google_ingreso


def demo(request):
    return {
        "es_demo": settings.LEX_DEMO,
        "registro_abierto": settings.LEX_REGISTRO_ABIERTO and not settings.LEX_DEMO,
        # El correo de la plataforma (LEX_EMAIL_FROM), para las páginas públicas.
        "contacto": parseaddr(settings.DEFAULT_FROM_EMAIL)[1],
        "ingreso_google": google_ingreso.disponible(),
    }
