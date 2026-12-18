"""Cabeceras que le dicen al navegador qué puede cargar la página y qué puede guardar.

La política de contenido (CSP) es una segunda barrera: si alguna vez se colara HTML ajeno
en una pantalla, el navegador no ejecuta scripts que no vengan de Foja.
Normas que se siguen: docs/seguridad.md.
"""

from datetime import timedelta

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.cache import cache_control

POLITICA = "; ".join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
    # El ingreso con Google y la conexión del calendario salen de un formulario hacia Google.
    "form-action 'self' https://accounts.google.com",
))

PERMISOS = ", ".join(
    f"{funcion}=()" for funcion in (
        "camera", "microphone", "geolocation", "payment", "usb", "serial", "bluetooth",
        "magnetometer", "gyroscope", "accelerometer", "browsing-topics",
    )
)


class Cabeceras:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        cabeceras = respuesta.headers
        cabeceras.setdefault("Content-Security-Policy", POLITICA)
        cabeceras.setdefault("Permissions-Policy", PERMISOS)
        # Otros sitios no pueden incrustar ni leer lo que devuelve Foja (adjuntos incluidos).
        cabeceras.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        usuario = getattr(request, "user", None)
        if usuario is not None and usuario.is_authenticated:
            # Datos de clientes: que el navegador no guarde copia (PC compartida, botón
            # "atrás" después de salir). OWASP ASVS, datos sensibles en el cliente.
            cabeceras.setdefault("Cache-Control", "no-store, private")
        equipo = getattr(request, "foja_equipo", None)
        if equipo:
            from usuarios import frenos

            respuesta.set_cookie(
                frenos.COOKIE_EQUIPO, equipo, max_age=frenos.DIAS_EQUIPO * 24 * 3600,
                secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite="Lax",
            )
        return respuesta


@cache_control(max_age=86400, public=True)
def security_txt(request):
    """Dónde avisar si alguien encuentra una falla (RFC 9116)."""
    contacto = settings.LEX_CONTACTO_SEGURIDAD
    if not contacto:
        return HttpResponse(status=404)
    vence = (timezone.now() + timedelta(days=180)).replace(microsecond=0)
    lineas = [
        f"Contact: {contacto}",
        f"Expires: {vence.isoformat().replace('+00:00', 'Z')}",
        "Preferred-Languages: es, en",
        f"Canonical: {request.build_absolute_uri()}",
        f"Policy: {request.build_absolute_uri('/privacidad/')}",
    ]
    return HttpResponse("\n".join(lineas) + "\n", content_type="text/plain; charset=utf-8")
