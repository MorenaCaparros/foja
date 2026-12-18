"""Correos de la plataforma: verificación, invitaciones y avisos a los admins y a soporte.

Nunca llevan datos de causas ni de clientes: solo nombres de personas y del estudio.
"""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail

registro = logging.getLogger(__name__)

PIE = "\n\n—\nFoja · Gestión del estudio\nSi no esperabas este correo, podés ignorarlo."


def enviar(destinos, asunto, texto, *, avisar_error=False):
    """Manda el correo. Los avisos no frenan nada si falla; la verificación sí avisa."""
    destinos = sorted({d for d in destinos if d})
    if not destinos:
        return False
    try:
        send_mail(f"Foja: {asunto}", texto + PIE, settings.DEFAULT_FROM_EMAIL, destinos)
    except Exception:
        registro.exception("No se pudo mandar el correo «%s»", asunto)
        if avisar_error:
            raise
        return False
    return True


def correos_de_admins(estudio_id, sin=()):
    from usuarios.models import Usuario

    from .models import Membresia

    return list(
        Membresia.objects.filter(estudio_id=estudio_id, activa=True, rol=Usuario.Rol.ADMIN)
        .exclude(usuario_id__in=[getattr(u, "pk", u) for u in sin])
        .values_list("usuario__email", flat=True)
    )


def correos_de_soporte():
    return list(
        get_user_model().objects.filter(is_superuser=True, is_active=True)
        .values_list("email", flat=True)
    )


def avisar_admins(estudio_id, asunto, texto, sin=()):
    return enviar(correos_de_admins(estudio_id, sin), asunto, texto)


def avisar_soporte(asunto, texto):
    return enviar(correos_de_soporte(), asunto, texto)


def nombre(usuario):
    return usuario.get_full_name() or usuario.username
