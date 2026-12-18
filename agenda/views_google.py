from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from comun.vistas import requiere, volver_a
from estudios import actual

from .google import cliente, sync
from .models import ConexionGoogle, EnlaceGoogle

DIRECCIONES_LOCALES = ("127.0.0.1", "localhost")


def _exigir_configurar(request):
    """Cada persona conecta su propia cuenta de Google (no en la demo)."""
    if settings.LEX_DEMO:
        raise PermissionDenied


def _puede_conectar_desde_aca(request):
    # En la PC del estudio (instalador), Google solo devuelve la autorización a la misma
    # computadora. En la web, a la dirección pública registrada en Google.
    if not settings.LEX_INSTALADO:
        return True
    return request.get_host().split(":")[0] in DIRECCIONES_LOCALES


@requiere("agenda.view_evento")
def estado(request):
    if settings.LEX_DEMO:
        raise PermissionDenied
    return render(request, "agenda/google.html", {
        "conexion": sync.conexion_de(request.user),
        "configurado": bool(settings.LEX_GOOGLE_CLIENT_ID),
        "local": _puede_conectar_desde_aca(request),
        "revisar": sync.pendientes_de_revision(request.user),
        "alcances": ConexionGoogle.Alcance.choices,
        "otras": sync.conectadas().exclude(usuario=request.user).select_related("usuario"),
    })


@require_POST
@requiere("agenda.view_evento")
def conectar(request):
    _exigir_configurar(request)
    if not settings.LEX_GOOGLE_CLIENT_ID or not _puede_conectar_desde_aca(request):
        messages.error(request, "Conectá desde la PC servidor, con las claves ya configuradas.")
        return redirect("google")
    redireccion = request.build_absolute_uri(reverse("google_volver"))
    url, estado_oauth, verificador = cliente.nuevo_pedido_de_permiso(redireccion)
    # El estudio va con el pedido: si entretanto cambia de estudio, no se guarda en otro.
    request.session["google_oauth"] = [estado_oauth, verificador, redireccion, actual.actual_id()]
    return redirect(url)


@requiere("agenda.view_evento")
def volver(request):
    _exigir_configurar(request)
    # La misma dirección sirve para conectar el Drive del estudio (ya registrada en Google).
    from drive import views as drive

    if drive.es_respuesta_de_drive(request):
        return drive.volver(request)
    guardado = request.session.pop("google_oauth", None)
    if (
        not guardado or len(guardado) < 4 or request.GET.get("state") != guardado[0]
        or guardado[3] != actual.actual_id()
    ):
        messages.error(request, "El pedido de autorización no coincide. Empezá de nuevo.")
    elif "code" not in request.GET:
        messages.error(request, "No se autorizó el acceso en Google.")
    else:
        try:
            token = cliente.canjear_codigo(request.GET["code"], guardado[1], guardado[2])
            sync.conectar(token, request.user)
            messages.success(request, "Cuenta conectada. Ya podés sincronizar.")
        except cliente.ErrorGoogle as error:
            messages.error(request, str(error))
    return redirect("google")


@require_POST
@requiere("agenda.change_evento")
def sincronizar_ahora(request):
    if settings.LEX_DEMO:
        raise PermissionDenied
    try:
        resumen = sync.sincronizar(sync.conexion_de(request.user))
    except cliente.ErrorGoogle as error:
        messages.error(request, str(error))
    else:
        if resumen is None:
            messages.error(request, "No hay cuenta conectada o ya se está sincronizando.")
        else:
            messages.success(request, (
                f"Sincronizado: {resumen['enviados']} enviados, {resumen['nuevos']} nuevos de "
                f"Google, {resumen['actualizados']} actualizados, {resumen['a_revisar']} a revisar."
            ))
    return redirect("google")


@require_POST
@requiere("agenda.view_evento")
def opciones(request):
    _exigir_configurar(request)
    con = sync.conexion_de(request.user)
    if con.pk is None:
        messages.error(request, "Primero conectá tu cuenta de Google.")
        return redirect("google")
    con.enviar_detalle = request.POST.get("enviar_detalle") == "1"
    if request.POST.get("alcance") in ConexionGoogle.Alcance.values:
        con.alcance = request.POST["alcance"]
    con.save(update_fields=["enviar_detalle", "alcance"])
    messages.success(request, "Guardado. Se aplica en la próxima sincronización.")
    return redirect("google")


@require_POST
@requiere("agenda.view_evento")
def desconectar(request):
    _exigir_configurar(request)
    sync.desconectar(sync.conexion_de(request.user))
    messages.success(request, "Cuenta desconectada. El calendario sigue en Google.")
    return redirect("google")


@require_POST
@requiere("agenda.change_evento")
def revisar(request, pk):
    # Solo lo que quedó para revisar en el Google de quien está usando el sistema.
    enlace = get_object_or_404(
        EnlaceGoogle.objects.select_related("evento", "conexion"),
        evento_id=pk, conexion__usuario=request.user,
    )
    usar = request.POST.get("usar")
    if usar not in ("google", "sistema"):
        messages.error(request, "Elegí una opción.")
    elif not (enlace.borrado or enlace.propuesto):
        messages.success(request, "Eso ya estaba resuelto.")
    else:
        if usar == "google" and enlace.borrado:
            if not request.user.has_perm("agenda.delete_evento"):
                raise PermissionDenied
        sync.resolver(enlace, usar == "google")
        messages.success(request, "Listo.")
    return redirect(volver_a(request, reverse("google")))
