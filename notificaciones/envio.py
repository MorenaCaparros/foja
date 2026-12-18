"""Armar y mandar los avisos al celular.

Los textos nunca llevan carátulas, nombres de clientes ni el título del evento (puede
decir "Llamar a Juan Pérez"): solo el tipo, la hora, el número de causa y el estudio.
Así no queda nada sensible en la pantalla bloqueada ni en los servidores de avisos.
"""

import json
import logging
from collections import Counter, defaultdict
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

from agenda.models import Evento
from estudios.consola import cada_estudio
from estudios.models import Membresia

from .models import Enviado, Preferencia, Suscripcion

registro = logging.getLogger(__name__)

# Servicios de avisos de los navegadores. A otra dirección no se le manda nada.
SERVICIOS = (
    "fcm.googleapis.com", "android.googleapis.com",  # Chrome, Edge en Android, Samsung
    "updates.push.services.mozilla.com",  # Firefox
    "push.apple.com",  # Safari en iPhone y Mac
    "notify.windows.com",  # Edge en Windows
)
VIGENCIA = 12 * 3600  # si el equipo está apagado, el aviso espera hasta 12 horas
MAXIMO_EQUIPOS = 10


class AvisosNoConfigurados(Exception):
    pass


def servicio_valido(endpoint):
    partes = urlsplit(endpoint or "")
    anfitrion = (partes.hostname or "").lower()
    return partes.scheme == "https" and any(
        anfitrion == s or anfitrion.endswith("." + s) for s in SERVICIOS
    )


def configurado():
    return bool(settings.LEX_VAPID_PUBLICA and settings.LEX_VAPID_PRIVADA)


def empujar(suscripcion, datos):
    """Manda un aviso a un equipo. Si el equipo ya no existe, lo borra. True si llegó."""
    from pywebpush import WebPushException, webpush

    if not configurado():
        raise AvisosNoConfigurados("Faltan las claves de los avisos (LEX_VAPID_*).")
    if not servicio_valido(suscripcion.endpoint):
        suscripcion.delete()
        return False
    try:
        webpush(
            subscription_info={
                "endpoint": suscripcion.endpoint,
                "keys": {"p256dh": suscripcion.p256dh, "auth": suscripcion.auth},
            },
            data=json.dumps(datos, ensure_ascii=False),
            vapid_private_key=settings.LEX_VAPID_PRIVADA,
            vapid_claims={"sub": settings.LEX_VAPID_CONTACTO},
            ttl=VIGENCIA,
            timeout=10,
        )
    except WebPushException as error:
        estado = getattr(error.response, "status_code", None)
        if estado in (404, 410):  # desinstalaron la app o quitaron el permiso
            suscripcion.delete()
        else:
            registro.warning("Aviso no enviado (%s): %s", estado, error)
        return False
    except Exception:
        registro.exception("Aviso no enviado")
        return False
    Suscripcion.objects.filter(pk=suscripcion.pk).update(ultimo_envio=timezone.now())
    return True


def a_la_persona(usuario, datos):
    """Manda el aviso a todos los equipos de la persona. Devuelve cuántos llegaron."""
    return sum(empujar(s, datos) for s in list(usuario.suscripciones.all()))


# --- Textos --------------------------------------------------------------------------

CUANDO = {0: "Hoy", 1: "Mañana"}
PLURALES = {"vencimiento": "vencimientos", "audiencia": "audiencias", "tarea": "tareas"}


def cuando(dias):
    return CUANDO.get(dias, f"En {dias} días")


def texto(eventos, dias, estudio=None):
    """Título y cuerpo, sin datos de clientes."""
    titulo = f"{cuando(dias)} en Foja" + (f" · {estudio}" if estudio else "")
    if len(eventos) == 1:
        evento = eventos[0]
        partes = [evento.get_tipo_display()]
        if evento.hora:
            partes.append(f"a las {evento.hora:%H:%M}")
        if evento.expediente_id:
            numero = evento.expediente.numero
            partes.append(f"en la causa {numero}" if numero else "en una causa")
        return titulo, " ".join(partes)
    cuenta = Counter(e.tipo for e in eventos)
    detalle = [
        f"{n} {PLURALES[t] if n > 1 else dict(Evento.Tipo.choices)[t].lower()}"
        for t, n in sorted(cuenta.items())
    ]
    return titulo, ", ".join(detalle)


# --- Envío programado ----------------------------------------------------------------

def mandar(ahora=None):
    """Manda lo que corresponde ahora. Se puede llamar seguido: no repite avisos.

    Devuelve cuántos avisos llegaron a algún equipo.
    """
    if not configurado():
        raise AvisosNoConfigurados("Faltan las claves de los avisos (LEX_VAPID_*).")
    ahora = timezone.localtime(ahora)
    hoy = ahora.date()
    enviados = 0
    con_equipos = set(Suscripcion.objects.values_list("usuario_id", flat=True).distinct())
    if not con_equipos:
        return 0
    preferencias = {p.usuario_id: p for p in Preferencia.objects.filter(usuario_id__in=con_equipos)}
    varios = {
        u for u, n in Counter(
            Membresia.objects.filter(activa=True, usuario_id__in=con_equipos)
            .values_list("usuario_id", flat=True)
        ).items() if n > 1
    }
    for estudio in cada_estudio():
        miembros = (
            Membresia.objects.filter(estudio=estudio, activa=True, usuario_id__in=con_equipos)
            .select_related("usuario")
        )
        for membresia in miembros:
            usuario = membresia.usuario
            preferencia = preferencias.get(usuario.pk) or Preferencia(usuario=usuario)
            if ahora.hour < preferencia.hora:
                continue
            for dias in preferencia.dias():
                eventos = Evento.objects.filter(
                    cumplido=False, fecha=hoy + timedelta(days=dias),
                ).select_related("expediente").order_by("hora", "pk")
                if not preferencia.todo_el_estudio:
                    eventos = eventos.filter(responsable=usuario)
                nuevos = _sin_avisar(list(eventos), usuario, dias)
                if not nuevos:
                    continue
                titulo, cuerpo = texto(nuevos, dias, estudio.nombre if usuario.pk in varios else None)
                if a_la_persona(usuario, {
                    "titulo": titulo, "cuerpo": cuerpo, "url": "/agenda/",
                    "etiqueta": f"foja-{estudio.pk}-{hoy + timedelta(days=dias)}",
                }):
                    # Se anota después de mandarlo: si no llegó, se intenta en la próxima pasada.
                    Enviado.objects.bulk_create([
                        Enviado(evento=e, usuario=usuario, dias_antes=dias, fecha=e.fecha)
                        for e in nuevos
                    ], ignore_conflicts=True)
                    enviados += 1
    return enviados


def _sin_avisar(eventos, usuario, dias):
    """Los que todavía no se avisaron con esa anticipación (y en esa fecha)."""
    avisados = set(
        Enviado.objects.filter(usuario=usuario, dias_antes=dias, evento__in=eventos)
        .values_list("evento_id", "fecha")
    )
    return [e for e in eventos if (e.pk, e.fecha) not in avisados]


def limpiar(dias=60):
    """Lo anotado de eventos ya pasados no hace falta."""
    viejo = timezone.localdate() - timedelta(days=dias)
    return Enviado.todos.filter(fecha__lt=viejo).delete()[0]
