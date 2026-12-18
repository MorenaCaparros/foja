from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from . import actual
from .models import Membresia

CLAVE_SESION = "estudio_id"


def estudios_de(usuario):
    """Los estudios donde la persona tiene una membresía activa: [(id, nombre)]."""
    return list(
        Membresia.objects.filter(usuario=usuario, activa=True)
        .order_by("estudio__nombre").values_list("estudio_id", "estudio__nombre")
    )


def _sin_estudio_permitido(request):
    """Lo que puede abrir una cuenta sin estudio."""
    if request.path.startswith(settings.STATIC_URL or "/static/"):
        return True
    libres = {reverse(n) for n in ("logout", "cuenta", "nuevo_estudio", "segundo_paso",
                                  "privacidad", "terminos", "google_ingreso",
                                  "google_ingreso_volver", "google_desvincular")}
    return request.path in libres or request.path.startswith("/invitacion/")


class EstudioActual:
    """Fija el estudio con el que trabaja la persona durante todo el pedido.

    Una cuenta puede estar en varios estudios: se usa el elegido en la sesión, siempre que
    siga siendo miembro; si no, el primero. Sin ningún estudio solo ve la pantalla que lo
    explica. Si algo intenta leer datos sin estudio (por ejemplo, una cuenta de la
    plataforma que abre una pantalla de causas), se responde 403.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = request.user
        estudio_id = None
        request.estudios = []
        if usuario.is_authenticated:
            request.estudios = estudios_de(usuario)
            validos = {e for e, _ in request.estudios}
            elegido = request.session.get(CLAVE_SESION)
            if elegido in validos:
                estudio_id = elegido
            elif validos:
                estudio_id = request.estudios[0][0]
                request.session[CLAVE_SESION] = estudio_id
        # Sin ningún estudio (la sacaron, o todavía no aceptó una invitación): no ve datos,
        # pero puede crear un estudio propio o aceptar una invitación.
        sin_estudio = (
            usuario.is_authenticated and estudio_id is None and not usuario.is_superuser
            and not _sin_estudio_permitido(request)
        )
        request.estudio_id = estudio_id
        request.estudio_nombre = dict(request.estudios).get(estudio_id, "")
        marca = actual._actual.set(estudio_id)
        try:
            if sin_estudio:
                return render(request, "estudios/sin_estudio.html")
            return self.get_response(request)
        finally:
            actual._actual.reset(marca)

    def process_exception(self, request, exception):
        if isinstance(exception, actual.SinEstudio):
            return render(request, "estudios/sin_estudio.html", status=403)
        return None


class DobleFactorAdmins:
    """Quien administra un estudio no usa nada hasta activar la verificación en dos pasos.

    Puede administrar personas, Google y todos los datos: una clave sola no alcanza.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = request.user
        if (
            settings.LEX_DOBLE_FACTOR_ADMINS
            and not settings.LEX_DEMO
            and usuario.is_authenticated
            and not usuario.segundo_activo
            # Soporte (superusuario) puede todo en todos los estudios: siempre con dos pasos.
            and (usuario.is_superuser or (request.estudio_id and usuario.es_admin))
            and not self._libre(request)
        ):
            # Mi cuenta explica por qué y cómo activarla.
            destino = reverse("cuenta")
            if request.headers.get("HX-Request"):
                return HttpResponse(status=204, headers={"HX-Redirect": destino})
            return redirect(destino)
        return self.get_response(request)

    @staticmethod
    def _libre(request):
        """Lo que sí puede abrir mientras tanto: su cuenta, salir y pasar a otro estudio."""
        if request.path.startswith(settings.STATIC_URL or "/static/"):
            return True
        libres = {reverse(nombre) for nombre in ("cuenta", "logout", "segundo_paso",
                                                 "privacidad", "terminos", "google_ingreso",
                                                 "google_ingreso_volver", "google_desvincular")}
        elegir = request.path.startswith("/estudio/") and request.path.endswith("/elegir/")
        return request.path in libres or elegir
