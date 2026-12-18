from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView

from comun.seguridad import security_txt

admin.site.site_header = admin.site.site_title = "Foja · Configuración"
# El panel es solo para soporte (superusuario): sus listas y desplegables no se filtran por
# estudio. Los estudios configuran todo desde las pantallas de Foja.
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_superuser

urlpatterns = [
    # Un solo ingreso, con el mismo freno de intentos, también para el panel.
    path(".well-known/security.txt", security_txt, name="security_txt"),
    path("admin/login/", RedirectView.as_view(pattern_name="login", query_string=True)),
    path("admin/", admin.site.urls),
    # Públicas: las pide Google y se aceptan al crear la cuenta.
    path("privacidad/", TemplateView.as_view(template_name="legal/privacidad.html"), name="privacidad"),
    path("terminos/", TemplateView.as_view(template_name="legal/terminos.html"), name="terminos"),
    path("calculos/", login_required(TemplateView.as_view(template_name="calculos.html")), name="calculos"),
    path("", include("instalacion.urls")),
    path("", include("usuarios.urls")),
    path("", include("estudios.urls")),
    path("", include("drive.urls")),
    path("", include("notificaciones.urls")),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("expedientes.urls")),
    path("", include("personas.urls")),
    path("", include("agenda.urls")),
    path("", include("caducidad.urls")),
    path("", include("plazos.urls")),
    path("", include("liquidaciones.urls")),
    path("", include("modelos.urls")),
    path("", include("honorarios.urls")),
    path("", include("consultas.urls")),
    path("", include("auditoria.urls")),
]
