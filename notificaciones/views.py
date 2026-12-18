import json
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from comun.vistas import requiere

from . import envio
from .models import Preferencia, Suscripcion

TRABAJADOR = Path(settings.BASE_DIR) / "static" / "sw.js"
ANTICIPACION = [(0, "El mismo día"), (1, "El día anterior"), (3, "Tres días antes (72 horas)")]


def trabajador(request):
    """El service worker va en la raíz para poder recibir avisos de todo el sitio."""
    respuesta = HttpResponse(TRABAJADOR.read_text(encoding="utf-8"), content_type="application/javascript")
    respuesta["Cache-Control"] = "no-cache"
    return respuesta


class PreferenciaForm(forms.ModelForm):
    anticipacion = forms.TypedMultipleChoiceField(
        label="Avisarme", choices=ANTICIPACION, coerce=int, required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    hora = forms.TypedChoiceField(
        label="Desde qué hora", coerce=int, choices=[(h, f"{h}:00") for h in range(6, 22)],
    )

    class Meta:
        model = Preferencia
        fields = ["hora", "todo_el_estudio"]

    field_order = ["anticipacion", "hora", "todo_el_estudio"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["anticipacion"].initial = self.instance.dias()

    def save(self, commit=True):
        self.instance.dias_antes = ",".join(str(d) for d in self.cleaned_data["anticipacion"])
        return super().save(commit)


@requiere()
def avisos(request):
    preferencia = Preferencia.objects.filter(usuario=request.user).first() or Preferencia(usuario=request.user)
    form = PreferenciaForm(request.POST or None, instance=preferencia)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Guardado.")
        return redirect("avisos")
    return render(request, "notificaciones/avisos.html", {
        "form": form, "equipos": request.user.suscripciones.all(),
        "clave_publica": settings.LEX_VAPID_PUBLICA, "configurado": envio.configurado(),
    })


def _json(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


@require_POST
@requiere()
def suscribir(request):
    datos = _json(request)
    endpoint = str(datos.get("endpoint", ""))[:1000]
    claves = datos.get("keys") or {}
    if not envio.servicio_valido(endpoint) or not claves.get("p256dh") or not claves.get("auth"):
        return JsonResponse({"error": "Este navegador mandó datos que no se reconocen."}, status=400)
    existente = Suscripcion.objects.filter(endpoint=endpoint).first()
    if existente is None and request.user.suscripciones.count() >= envio.MAXIMO_EQUIPOS:
        return JsonResponse({"error": "Ya hay demasiados equipos con avisos. Quitá alguno."}, status=400)
    # Si el equipo era de otra cuenta (se cambió de usuario en ese celular), pasa a esta.
    Suscripcion.objects.update_or_create(endpoint=endpoint, defaults={
        "usuario": request.user, "p256dh": str(claves["p256dh"])[:200],
        "auth": str(claves["auth"])[:100], "equipo": str(datos.get("equipo", ""))[:120],
    })
    return JsonResponse({"ok": True})


@require_POST
@requiere()
def quitar(request):
    endpoint = _json(request).get("endpoint") or ""
    pk = request.POST.get("equipo")
    equipos = request.user.suscripciones.all()
    equipos = equipos.filter(pk=pk) if pk else equipos.filter(endpoint=endpoint)
    equipos.delete()
    if pk:
        messages.success(request, "Ese equipo ya no recibe avisos.")
        return redirect("avisos")
    return JsonResponse({"ok": True})


@require_POST
@requiere()
def probar(request):
    try:
        llegaron = envio.a_la_persona(request.user, {
            "titulo": "Foja", "cuerpo": "Los avisos funcionan en este equipo.", "url": "/",
            "etiqueta": "foja-prueba",
        })
    except envio.AvisosNoConfigurados:
        llegaron = 0
    if llegaron:
        messages.success(request, f"Aviso de prueba mandado a {llegaron} equipo(s).")
    else:
        messages.error(request, "No llegó a ningún equipo. Activá los avisos en este equipo y probá de nuevo.")
    return redirect("avisos")


@csrf_exempt
@require_POST
def tarea_avisos(request):
    """La llama la tarea programada (cada 5 a 10 minutos) con la clave del servidor.

    Manda los avisos al celular y sincroniza los Google Calendar conectados.
    """
    clave = settings.LEX_TAREAS_CLAVE
    recibida = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not clave or not constant_time_compare(recibida, clave):
        raise Http404
    resultado = {}
    try:
        resultado["avisos"] = envio.mandar()
        envio.limpiar()
    except envio.AvisosNoConfigurados:
        resultado["avisos"] = "faltan las claves de los avisos"
    # La misma tarea sincroniza los Google Calendar conectados (si hay claves de Google).
    if settings.LEX_GOOGLE_CLIENT_ID and not settings.LEX_DEMO:
        from agenda.google import sync
        from estudios.consola import cada_estudio

        resumenes, errores = sync.sincronizar_todo(cada_estudio)
        resultado["google"] = {"sincronizadas": len(resumenes), "con_error": len(errores)}
    # Valor del JUS publicado por la SCBA (a lo sumo dos veces por día).
    if not settings.LEX_DEMO and not settings.LEX_INSTALADO:
        from honorarios import oficiales

        nuevos = oficiales.revisar_si_toca()
        if nuevos:
            resultado["jus_nuevos"] = [f"{f:%Y-%m}" for f in nuevos]
    if settings.LEX_ARCHIVOS_EN_DRIVE:
        from drive import servicio as drive

        try:
            resultado["drive_revisados"] = drive.revisar_todas()  # espacio usado, una vez por día
        except Exception:  # noqa: BLE001 - que una falla de Google no corte los avisos
            resultado["drive_revisados"] = 0
    return JsonResponse(resultado)
