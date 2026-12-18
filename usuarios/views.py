import time

import segno
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.signals import user_login_failed
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from auditoria import registro
from comun.vistas import requiere

from . import frenos, segundo_paso
from .models import Usuario

PENDIENTE = "segundo_paso"
NUEVO = "segundo_paso_nuevo"
VENCE_EN = 5 * 60  # segundos para escribir el código después de la clave
FRENADO = f"Demasiados intentos fallidos. Esperá {frenos.MINUTOS} minutos y probá de nuevo."


def pedir_codigo(request, usuario, destino):
    """La clave estuvo bien: falta el código. Todavía no hay sesión iniciada."""
    request.session[PENDIENTE] = {
        "usuario": usuario.pk, "marca": usuario.get_session_auth_hash(),
        "vence": time.time() + VENCE_EN, "destino": destino,
    }
    return redirect("segundo_paso")


def _pendiente(request):
    datos = request.session.get(PENDIENTE)
    if not datos or datos["vence"] < time.time():
        return None, None
    usuario = Usuario.objects.filter(pk=datos["usuario"], is_active=True).first()
    # Si entretanto cambió la clave, hay que empezar de nuevo.
    if not usuario or not constant_time_compare(datos["marca"], usuario.get_session_auth_hash()):
        return None, None
    return usuario, datos


def _fallo(request, usuario):
    # Cuenta para el mismo freno que las claves equivocadas.
    user_login_failed.send(
        sender=__name__, credentials={"username": usuario.username}, request=request,
    )


@never_cache
@sensitive_post_parameters()
def codigo(request):
    usuario, datos = _pendiente(request)
    if not usuario:
        request.session.pop(PENDIENTE, None)
        messages.error(request, "Pasó mucho tiempo. Ingresá de nuevo.")
        return redirect("login")
    error = ""
    if request.method == "POST":
        if frenos.frenado(request, usuario.username):
            error = FRENADO
        else:
            usado = segundo_paso.usar(usuario.pk, request.POST.get("codigo", ""))
            if usado:
                del request.session[PENDIENTE]
                login(request, usuario, backend="usuarios.backends.RolBackend")
                if usado == "recuperacion":
                    quedan = len(Usuario.objects.get(pk=usuario.pk).segundo_recuperacion)
                    messages.warning(
                        request, f"Usaste un código de recuperación. Te quedan {quedan}.",
                    )
                destino = datos["destino"]
                if not url_has_allowed_host_and_scheme(
                    destino, allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    destino = settings.LOGIN_REDIRECT_URL
                return redirect(destino)
            _fallo(request, usuario)
            error = (
                FRENADO if frenos.frenado(request, usuario.username)
                else "Ese código no sirve. Probá con el siguiente."
            )
    return render(request, "usuarios/codigo.html", {"error": error, "hora": timezone.now()})


class ClaveForm(forms.Form):
    clave = forms.CharField(
        label="Tu clave", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request

    def clean_clave(self):
        clave, usuario = self.cleaned_data["clave"], self.request.user
        if not usuario.has_usable_password():
            raise forms.ValidationError(
                "Entrás con Google y todavía no tenés clave de Foja: creala en Mi cuenta."
            )
        if frenos.frenado(self.request, usuario.username):
            raise forms.ValidationError(FRENADO)
        if not usuario.check_password(clave):
            _fallo(self.request, usuario)
            raise forms.ValidationError("La clave no es correcta.")
        return clave


@requiere()
@sensitive_post_parameters()
def cuenta(request):
    if settings.LEX_DEMO:
        raise Http404  # los usuarios de la demo se comparten
    usuario = request.user
    form = ClaveForm(request=request)
    contexto = {}
    accion = request.POST.get("accion")
    nuevo = request.session.get(NUEVO)
    sin_clave = not usuario.has_usable_password()
    if accion == "empezar" and sin_clave and not usuario.segundo_activo:
        # Entró con Google hace un momento y no tiene clave de Foja que pedirle.
        nuevo = request.session[NUEVO] = segundo_paso.nuevo_secreto()
    elif accion in ("empezar", "quitar"):
        form = ClaveForm(request.POST, request=request)
        if form.is_valid():
            if accion == "empezar" and not usuario.segundo_activo:
                nuevo = request.session[NUEVO] = segundo_paso.nuevo_secreto()
            elif accion == "quitar" and usuario.segundo_activo:
                segundo_paso.quitar(usuario)
                update_session_auth_hash(request, usuario)
                _anotar(usuario, "Verificación en dos pasos desactivada")
                messages.success(request, "Verificación en dos pasos desactivada.")
                return redirect("cuenta")
    elif accion == "confirmar" and nuevo and not usuario.segundo_activo:
        paso = segundo_paso.verificar(nuevo, request.POST.get("codigo", ""))
        if paso is None:
            contexto["error"] = (
                "Ese código no coincide. Revisá la hora del teléfono y de esta computadora."
            )
        else:
            contexto["codigos"] = segundo_paso.activar(usuario, nuevo, paso)
            update_session_auth_hash(request, usuario)  # las otras sesiones se cierran
            del request.session[NUEVO]
            nuevo = None
            _anotar(usuario, "Verificación en dos pasos activada")
    elif accion == "crear_clave" and not usuario.has_usable_password():
        nueva = SetPasswordForm(usuario, request.POST)
        if nueva.is_valid():
            nueva.save()
            update_session_auth_hash(request, usuario)
            _anotar(usuario, "Creó una clave de Foja")
            messages.success(request, "Clave creada. Ahora también podés ingresar con usuario y clave.")
            return redirect("cuenta")
        contexto["form_clave"] = nueva
    elif accion == "cancelar":
        request.session.pop(NUEVO, None)
        return redirect("cuenta")
    if nuevo and not usuario.segundo_activo:
        direccion = segundo_paso.direccion(nuevo, usuario.username)
        contexto.update(
            secreto=segundo_paso.agrupado(nuevo), direccion=direccion, qr=_qr(direccion),
        )
    if not usuario.has_usable_password():
        contexto.setdefault("form_clave", SetPasswordForm(usuario))
    obligatorio = (
        settings.LEX_DOBLE_FACTOR_ADMINS and not usuario.segundo_activo
        and getattr(request, "estudio_id", None) and usuario.es_admin
    )
    return render(request, "usuarios/cuenta.html", {
        "form": form, "obligatorio": obligatorio, "sin_clave": sin_clave, "quedan": len(usuario.segundo_recuperacion), **contexto,
    })


def _qr(texto):
    """El código como dibujo dentro de la página: no se guarda en ningún lado."""
    # El SVG lo arma la librería a partir de puntos; el texto no queda escrito en él.
    return mark_safe(segno.make(texto, error="m").svg_inline(  # noqa: S308
        scale=5, border=4, dark="#000", light="#fff", title="Código QR para la aplicación",
    ))


def _anotar(usuario, que):
    registro.anotar(
        "cambio", "usuarios.usuario", f"{que}: {usuario.username}", objeto_id=usuario.pk,
    )
