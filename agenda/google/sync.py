"""Sincronización ida y vuelta entre la agenda y el calendario de Google de cada persona.

Cada persona conecta su cuenta (una `ConexionGoogle` por persona y estudio) y elige si van
sus vencimientos o los de todo el estudio. Un mismo evento puede estar en varios
calendarios: lo que une un evento con cada calendario es un `EnlaceGoogle`.

Reglas, pensadas para que nada importante se pierda sin que alguien lo vea:
- Lo creado en Google entra al sistema como tarea sin causa, a cargo de esa persona.
- Borrar en Google no borra nada acá: queda para confirmar.
- Si en Google se mueve un vencimiento, o algo cambió en los dos lados, se pregunta.
- Lo demás se aplica solo.
- Si un evento deja de estar a cargo de la persona (y solo copia lo suyo), sale de su Google.
"""

import contextvars
import hashlib
import logging
import threading
import json
import uuid
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from estudios.base import EstudioActivo

from ..models import BorradoPendiente, ConexionGoogle, EnlaceGoogle, Evento
from . import cifrado
from .cliente import Cliente, ErrorGoogle

NOMBRE_CALENDARIO = "Estudio"
DIAS_HACIA_ATRAS = 30
BLOQUEO = timedelta(minutes=10)
_sincronizando = contextvars.ContextVar("sincronizando", default=False)
log = logging.getLogger(__name__)
MARCA_CUMPLIDO = "✓ "
SIN_TITULO = "(sin título)"


def conexion_de(usuario):
    """La conexión de la persona en el estudio activo (sin guardar si no tiene)."""
    return ConexionGoogle.objects.filter(usuario=usuario).first() or ConexionGoogle(usuario=usuario)


def cliente_para(con):
    try:
        return Cliente(cifrado.descifrar(con.token_cifrado))
    except ValueError as error:
        raise ErrorGoogle("No se puede leer la autorización guardada. Volvé a conectar.") from error


# --- Traducción entre un evento del sistema y uno de Google ---

def con_titulo(enlace, detalle):
    """¿El título viaja en ambos sentidos? Si no, Google solo ve tipo y número de causa."""
    return detalle or bool(enlace and enlace.origen)


def huella(evento, detalle):
    valores = [
        evento.titulo, str(evento.fecha), str(evento.hora), evento.tipo, evento.cumplido,
        evento.expediente_id, detalle,
    ]
    return hashlib.sha256(json.dumps(valores).encode()).hexdigest()


def hacia_google(evento, detalle, enlace=None):
    descripcion = ""
    if con_titulo(enlace, detalle):
        titulo = evento.titulo
    else:
        numero = evento.expediente.numero if evento.expediente else ""
        titulo = " · ".join(p for p in (evento.get_tipo_display(), numero) if p)
    if detalle:
        causa = str(evento.expediente) if evento.expediente else ""
        descripcion = " · ".join(p for p in (evento.get_tipo_display(), causa) if p)
    if evento.cumplido:
        titulo = MARCA_CUMPLIDO + titulo
    if evento.hora:
        inicio = datetime.combine(evento.fecha, evento.hora)
        zona = timezone.get_current_timezone_name()
        # "date": None borra el valor anterior al pasar de día completo a con hora.
        desde = {"dateTime": inicio.isoformat(), "timeZone": zona, "date": None}
        fin = inicio + timedelta(hours=1)
        hasta = {"dateTime": fin.isoformat(), "timeZone": zona, "date": None}
    else:
        desde = {"date": evento.fecha.isoformat(), "dateTime": None, "timeZone": None}
        siguiente = evento.fecha + timedelta(days=1)
        hasta = {"date": siguiente.isoformat(), "dateTime": None, "timeZone": None}
    return {"summary": titulo, "description": descripcion, "start": desde, "end": hasta}


def valores_de(item):
    """Título, fecha y hora de un evento de Google, en un formato comparable."""
    inicio = item.get("start", {})
    if inicio.get("dateTime"):
        momento = datetime.fromisoformat(inicio["dateTime"].replace("Z", "+00:00"))
        if momento.tzinfo:
            momento = timezone.localtime(momento)
        fecha, hora = momento.date().isoformat(), f"{momento:%H:%M}"
    elif inicio.get("date"):
        fecha, hora = date.fromisoformat(inicio["date"]).isoformat(), ""
    else:
        return None
    titulo = (item.get("summary") or "").removeprefix(MARCA_CUMPLIDO).strip()
    return {"titulo": (titulo or SIN_TITULO)[:200], "fecha": fecha, "hora": hora}


def enviado(evento, detalle, enlace=None):
    """Lo que Google tiene después de que le mandamos este evento."""
    cuerpo = hacia_google(evento, detalle, enlace)
    return {
        "titulo": cuerpo["summary"].removeprefix(MARCA_CUMPLIDO).strip()[:200] or SIN_TITULO,
        "fecha": evento.fecha.isoformat(),
        "hora": f"{evento.hora:%H:%M}" if evento.hora else "",
    }


def aplicar(evento, valores, detalle, enlace):
    if con_titulo(enlace, detalle):
        evento.titulo = valores["titulo"]
    evento.fecha = date.fromisoformat(valores["fecha"])
    evento.hora = time.fromisoformat(valores["hora"]) if valores["hora"] else None


def en_alcance(con):
    """Los eventos que van al Google de esta conexión."""
    eventos = Evento.objects.all()
    if con.alcance == ConexionGoogle.Alcance.MIOS:
        eventos = eventos.filter(responsable_id=con.usuario_id)
    return eventos


# --- De Google hacia el sistema ---

def recibir(item, con, resumen):
    identificador = item["id"]
    if con.borrados.filter(google_id=identificador).exists():
        return
    enlace = con.enlaces.filter(google_id=identificador).select_related("evento").first()
    if item.get("status") == "cancelled":
        if enlace and not enlace.borrado:
            enlace.borrado, enlace.propuesto = True, None
            enlace.save(update_fields=["borrado", "propuesto"])
            resumen["a_revisar"] += 1
        return
    if item.get("recurrence") or item.get("recurringEventId"):
        resumen["repetidos"] += 1
        return
    valores = valores_de(item)
    if valores is None:
        return
    detalle = con.enviar_detalle
    if enlace is None:
        limite = timezone.localdate() - timedelta(days=DIAS_HACIA_ATRAS)
        if date.fromisoformat(valores["fecha"]) < limite:
            return
        enlace = EnlaceGoogle(
            conexion=con, google_id=identificador, origen=True, etag=item.get("etag", ""),
            ultimo=valores,
        )
        evento = Evento(tipo=Evento.Tipo.TAREA, responsable_id=con.usuario_id)
        aplicar(evento, valores, detalle, enlace)
        evento.save()
        enlace.evento, enlace.huella = evento, huella(evento, detalle)
        enlace.save()
        resumen["nuevos"] += 1
        return
    if item.get("etag") == enlace.etag:
        return  # es lo último que ya vimos o mandamos

    evento = enlace.evento
    enlace.etag = item.get("etag", "")
    enlace.borrado = False
    anterior = enlace.ultimo
    relevantes = ["fecha", "hora"] + (["titulo"] if con_titulo(enlace, detalle) else [])
    cambio_alla = anterior is not None and any(valores[c] != anterior[c] for c in relevantes)
    if cambio_alla:
        cambio_aca = huella(evento, detalle) != enlace.huella
        mueve_vencimiento = (
            evento.tipo == Evento.Tipo.VENCIMIENTO and valores["fecha"] != anterior["fecha"]
        )
        if cambio_aca or mueve_vencimiento or enlace.propuesto:
            enlace.propuesto = valores
            resumen["a_revisar"] += 1
        else:
            aplicar(evento, valores, detalle, enlace)
            evento.save()
            enlace.ultimo = valores
            enlace.huella = huella(evento, detalle)
            resumen["actualizados"] += 1
    enlace.save()


def traer(cliente, con, resumen):
    pagina, token = "", con.sync_token
    while True:
        try:
            respuesta = cliente.listar(con.calendario_id, token, pagina)
        except ErrorGoogle as error:
            if error.estado == 410 and token:  # venció la marca: se vuelve a leer todo
                token = pagina = ""
                continue
            raise
        for item in respuesta.get("items", []):
            recibir(item, con, resumen)
        pagina = respuesta.get("nextPageToken", "")
        if not pagina:
            break
    # Recién acá, con todo procesado, se avanza la marca.
    con.sync_token = respuesta.get("nextSyncToken", "")
    con.save(update_fields=["sync_token"])


# --- Del sistema hacia Google ---

def _borrar_en_google(cliente, con, google_id):
    try:
        cliente.borrar(con.calendario_id, google_id)
    except ErrorGoogle as error:
        if error.estado not in (404, 410):
            raise


def borrar_pendientes(cliente, con, resumen):
    for pendiente in list(con.borrados.all()):
        _borrar_en_google(cliente, con, pendiente.google_id)
        pendiente.delete()
        resumen["borrados"] += 1


def sacar_fuera_de_alcance(cliente, con, resumen):
    """Lo que ya no va a este Google (por ejemplo, pasó a otra persona) se borra allá."""
    for enlace in list(con.enlaces.exclude(evento__in=en_alcance(con))):
        if not enlace.borrado:
            _borrar_en_google(cliente, con, enlace.google_id)
            resumen["borrados"] += 1
        enlace.delete()


def mandar(cliente, con, resumen):
    detalle = con.enviar_detalle
    limite = timezone.localdate() - timedelta(days=DIAS_HACIA_ATRAS)
    enlaces = {e.evento_id: e for e in con.enlaces.all()}
    candidatos = en_alcance(con).filter(
        Q(cumplido=False) | Q(fecha__gte=limite) | Q(pk__in=list(enlaces)),
    ).select_related("expediente")
    for evento in candidatos:
        enlace = enlaces.get(evento.pk)
        if enlace and (enlace.propuesto or enlace.borrado):
            continue  # espera que alguien decida
        marca = huella(evento, detalle)
        if enlace and marca == enlace.huella:
            continue
        cuerpo = hacia_google(evento, detalle, enlace)
        try:
            if enlace and enlace.etag:
                respuesta = cliente.modificar(con.calendario_id, enlace.google_id, cuerpo)
            else:
                # El enlace se guarda antes de crear: si se corta, no se crea dos veces.
                if enlace is None:
                    enlace = EnlaceGoogle.objects.create(
                        conexion=con, evento=evento, google_id=uuid.uuid4().hex,
                    )
                try:
                    nuevo = {
                        c: {k: v for k, v in valor.items() if v is not None}
                        if isinstance(valor, dict) else valor
                        for c, valor in cuerpo.items()
                    }
                    respuesta = cliente.insertar(con.calendario_id, {"id": enlace.google_id, **nuevo})
                except ErrorGoogle as error:
                    if error.estado != 409:  # 409: ya existía
                        raise
                    respuesta = cliente.modificar(con.calendario_id, enlace.google_id, cuerpo)
        except ErrorGoogle as error:
            if error.estado in (404, 410) and enlace and enlace.etag:
                EnlaceGoogle.objects.filter(pk=enlace.pk).update(borrado=True)
                resumen["a_revisar"] += 1
                continue
            raise
        EnlaceGoogle.objects.filter(pk=enlace.pk).update(
            etag=respuesta.get("etag", ""), huella=marca, ultimo=enviado(evento, detalle, enlace),
        )
        resumen["enviados"] += 1


# --- Coordinación ---

def sincronizar(con, cliente=None):
    """Hace una pasada completa de una conexión. Devuelve el resumen, o None si no corresponde."""
    if con.pk is None or not con.conectada:
        return None
    ahora = timezone.now()
    libre = Q(en_curso_desde__isnull=True) | Q(en_curso_desde__lt=ahora - BLOQUEO)
    if not ConexionGoogle.objects.filter(libre, pk=con.pk).update(en_curso_desde=ahora):
        return None  # ya hay otra pasada corriendo
    resumen = dict.fromkeys(
        ["nuevos", "actualizados", "enviados", "borrados", "a_revisar", "repetidos"], 0,
    )
    propio = ConexionGoogle.objects.filter(pk=con.pk)
    marca = _sincronizando.set(True)  # lo que trae de Google no dispara otra pasada
    try:
        cliente = cliente or cliente_para(con)
        borrar_pendientes(cliente, con, resumen)
        traer(cliente, con, resumen)
        sacar_fuera_de_alcance(cliente, con, resumen)
        mandar(cliente, con, resumen)
    except ErrorGoogle as error:
        mensaje = str(error)
        if error.codigo == "invalid_grant":
            mensaje = "Se perdió la autorización de Google: hay que volver a conectar."
        propio.update(ultimo_error=mensaje)
        raise
    else:
        propio.update(ultimo_error="", ultima_sincronizacion=timezone.now())
    finally:
        propio.update(en_curso_desde=None)
        _sincronizando.reset(marca)
    return resumen


def al_momento(estudio_id):
    """Después de un cambio en la agenda, manda a Google sin esperar la tarea programada.

    Corre aparte, para no demorar la pantalla. Si falla, la tarea de cada 10 minutos lo repite.
    """
    from django.conf import settings
    from django.db import connection, transaction

    from estudios import actual

    if (_sincronizando.get() or not estudio_id or not settings.LEX_GOOGLE_AL_MOMENTO
            or not settings.LEX_GOOGLE_CLIENT_ID):
        return

    def pasada():
        try:
            with actual.activar(estudio_id):
                for con in list(conectadas()):
                    try:
                        sincronizar(con)
                    except Exception:  # noqa: BLE001 - nunca romper por esto
                        log.warning("Google al momento: falló una conexión del estudio %s", estudio_id)
        finally:
            connection.close()

    transaction.on_commit(lambda: threading.Thread(target=pasada, daemon=True).start())


def conectadas():
    """Las conexiones activas del estudio activo."""
    return ConexionGoogle.objects.exclude(token_cifrado="").exclude(calendario_id="").filter(
        usuario__membresias__estudio_id=EstudioActivo(), usuario__membresias__activa=True,
    )


def olvidar_calendario(con):
    """Desliga todos los eventos del calendario anterior de esa conexión."""
    con.enlaces.all().delete()
    con.borrados.all().delete()


def conectar(token, usuario, cliente=None):
    """Guarda la autorización y usa el calendario anterior, o crea uno nuevo."""
    con = conexion_de(usuario)
    cliente = cliente or Cliente(token)
    if con.calendario_id:
        try:
            cliente.listar(con.calendario_id)
        except ErrorGoogle as error:
            if error.estado not in (403, 404):
                raise
            con.calendario_id = ""  # otra cuenta, o el calendario se borró
    if not con.calendario_id:
        nuevo = cliente.crear_calendario(NOMBRE_CALENDARIO)
        if con.pk:
            olvidar_calendario(con)
        con.calendario_id, con.sync_token = nuevo, ""
    con.token_cifrado = cifrado.cifrar(token)
    con.ultimo_error, con.en_curso_desde = "", None
    con.save()
    return con


def desconectar(con):
    if con.pk:
        con.token_cifrado, con.ultimo_error = "", ""
        con.save(update_fields=["token_cifrado", "ultimo_error"])


# --- Decisiones de una persona sobre lo que quedó para revisar ---

def pendientes_de_revision(usuario):
    return EnlaceGoogle.objects.filter(
        Q(propuesto__isnull=False) | Q(borrado=True), conexion__usuario=usuario,
    ).select_related("evento", "evento__expediente").order_by("evento__fecha", "pk")


def resolver(enlace, usar_google):
    evento, detalle = enlace.evento, enlace.conexion.enviar_detalle
    if enlace.borrado:
        if usar_google:
            # Ya no está en ese Google: no hay que borrarlo de nuevo allá (sí en los demás).
            enlace.delete()
            evento.delete()
            return
        enlace.delete()  # se vuelve a crear en Google con otro identificador
        return
    if enlace.propuesto:
        enlace.ultimo = enlace.propuesto
        if usar_google:
            aplicar(evento, enlace.propuesto, detalle, enlace)
            evento.save()
            enlace.huella = huella(evento, detalle)
        else:
            enlace.huella = ""  # se vuelve a mandar lo del sistema
        enlace.propuesto = None
        enlace.save()


def sincronizar_todo(cada_estudio):
    """Una pasada por cada conexión de cada estudio. Un problema no frena a los demás.

    Devuelve (resúmenes, errores) con textos sin datos de causas.
    """
    resumenes, errores = [], []
    for estudio in cada_estudio():
        for con in list(conectadas().select_related("usuario")):
            nombre = f"Estudio {estudio.pk}, {con.usuario.username}"
            try:
                resumen = sincronizar(con)
            except ErrorGoogle as error:
                errores.append(f"{nombre}: {error}")
                continue
            if resumen is not None:
                resumenes.append((nombre, resumen))
    return resumenes, errores
