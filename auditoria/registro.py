"""Anota los cambios que se hacen desde las pantallas (y desde el panel).

Solo se anota lo que pasa dentro de un pedido del navegador: los comandos (migraciones,
datos inventados, restaurar un backup) no escriben nada. Tampoco se ven los cambios
hechos con `QuerySet.update()` o `bulk_create()`: si una pantalla los usa para algo
importante, tiene que llamar a `anotar`.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time, timedelta

from django.apps import apps
from django.db import models
from django.db.models.signals import post_save, pre_delete, pre_save
from django.utils import timezone

from .models import Cambio

# Modelo -> cómo se llama en pantalla.
MODELOS = {
    "expedientes.expediente": "Causa",
    "expedientes.parte": "Parte de una causa",
    "expedientes.movimiento": "Movimiento",
    "expedientes.escrito": "Escrito",
    "expedientes.documento": "Archivo",
    "personas.persona": "Persona",
    "agenda.evento": "Agenda",
    "agenda.diainhabil": "Día inhábil",
    "caducidad.control": "Control de caducidad",
    "caducidad.suspension": "Suspensión de caducidad",
    "caducidad.regla": "Regla de caducidad",
    "plazos.plazo": "Plazo frecuente",
    "modelos.modelo": "Modelo",
    "honorarios.honorario": "Honorario",
    "honorarios.pago": "Pago",
    "honorarios.valorunidad": "Valor de unidad",
    "honorarios.gasto": "Gasto de causa",
    "consultas.consulta": "Consulta",
    "usuarios.usuario": "Usuario",
    "estudios.membresia": "Persona del estudio",
}

# Datos que el sistema calcula solo: no los cambió nadie.
INTERNOS = {
    "busqueda", "caratula_busqueda", "texto", "texto_estado", "html", "version",
    "cargado_por", "creado_por", "modificado_por", "subido_por", "origen_google",
    "google_id", "google_etag", "google_hash", "google_ultimo", "google_origen",
    "google_propuesto", "google_borrado", "last_login", "date_joined", "is_staff",
    "segundo_activo", "segundo_secreto", "segundo_ultimo_paso", "segundo_recuperacion",
    "google_sub", "correo_confirmado",
}
# Se anota que cambiaron, sin copiar el contenido.
SIN_VALOR = {
    ("expedientes.escrito", "contenido"): "Texto",
    ("modelos.modelo", "contenido"): "Texto",
    ("usuarios.usuario", "password"): "Clave",
}
ETIQUETAS = {("expedientes.escrito", "eliminado"): "En la papelera desde"}

# El guardado automático escribe cada pocos segundos: se junta en una sola línea.
SE_JUNTAN = {"expedientes.escrito"}
RATO = timedelta(minutes=15)
LARGO_CAMBIO = 300
LARGO_BAJA = 5000  # lo borrado se guarda entero, para poder recuperarlo a mano

_pedido = ContextVar("pedido", default=None)
_callado = ContextVar("callado", default=False)


class Middleware:
    """Recuerda quién está haciendo el pedido mientras dura."""

    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        marca = _pedido.set(request)
        try:
            return self.siguiente(request)
        finally:
            _pedido.reset(marca)


@contextmanager
def sin_registrar():
    """Para cambios en bloque que se resumen con una sola línea (ver `anotar`)."""
    marca = _callado.set(True)
    try:
        yield
    finally:
        _callado.reset(marca)


def en_un_pedido():
    return _pedido.get() is not None


def anotar(accion, modelo, descripcion, **datos):
    """Una línea suelta, a nombre de quien esté usando el sistema."""
    request = _pedido.get()
    usuario = getattr(request, "user", None)
    if usuario is not None and not usuario.is_authenticated:
        usuario = None
    return Cambio.todos.create(  # también fuera de un estudio, como un ingreso frenado
        accion=accion, modelo=modelo, descripcion=descripcion[:300], usuario=usuario,
        quien=(usuario.get_full_name() or usuario.username) if usuario else "Sin ingresar",
        **datos,
    )


def conectar():
    for etiqueta in MODELOS:
        modelo = apps.get_model(etiqueta)
        pre_save.connect(_antes_de_guardar, sender=modelo)
        post_save.connect(_guardado, sender=modelo)
        pre_delete.connect(_borrado, sender=modelo)


def _activo(raw=False):
    return _pedido.get() is not None and not _callado.get() and not raw


def _antes_de_guardar(sender, instance, raw=False, **kwargs):
    instance._anterior = None
    if _activo(raw) and instance.pk is not None:
        instance._anterior = sender._base_manager.filter(pk=instance.pk).first()


def _guardado(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if not _activo(raw):
        return
    etiqueta = sender._meta.label_lower
    if created:
        _escribir(Cambio.Accion.ALTA, etiqueta, instance, {})
        return
    anterior = getattr(instance, "_anterior", None)
    if anterior is None:
        return
    campos = {}
    for campo in _campos(sender):
        if update_fields is not None and campo.name not in update_fields:
            continue
        if _crudo(campo, anterior) == _crudo(campo, instance):
            continue
        nombre = SIN_VALOR.get((etiqueta, campo.name))
        if nombre:
            campos[campo.name] = [nombre, None, None]
        else:
            campos[campo.name] = [
                _nombre(etiqueta, campo),
                _mostrar(campo, anterior, LARGO_CAMBIO),
                _mostrar(campo, instance, LARGO_CAMBIO),
            ]
    if campos:
        _escribir(Cambio.Accion.CAMBIO, etiqueta, instance, campos)


def _borrado(sender, instance, **kwargs):
    # Antes de borrar, mientras todavía existe todo lo relacionado.
    if not _activo():
        return
    etiqueta = sender._meta.label_lower
    campos = {}
    for campo in _campos(sender):
        if (etiqueta, campo.name) in SIN_VALOR:
            continue
        valor = _mostrar(campo, instance, LARGO_BAJA)
        if valor != "—":
            campos[campo.name] = [_nombre(etiqueta, campo), valor, ""]
    _escribir(Cambio.Accion.BAJA, etiqueta, instance, campos)


def _escribir(accion, etiqueta, objeto, campos):
    if etiqueta in SE_JUNTAN and accion == Cambio.Accion.CAMBIO and _juntar(etiqueta, objeto, campos):
        return
    anotar(
        accion, etiqueta, str(objeto), objeto_id=objeto.pk,
        expediente_id=_expediente(etiqueta, objeto), campos=campos,
        # Lo de otro estudio (como la membresía de un estudio nuevo) queda en ese estudio.
        estudio_id=getattr(objeto, "estudio_id", None),
    )


def _juntar(etiqueta, objeto, campos):
    """Suma los cambios a la última línea si es reciente y de la misma persona."""
    ultima = Cambio.objects.filter(modelo=etiqueta, objeto_id=objeto.pk).first()
    usuario = getattr(_pedido.get(), "user", None)
    ahora = timezone.now()
    if (
        ultima is None
        or usuario is None
        or ultima.usuario_id != usuario.pk
        or ultima.accion not in (Cambio.Accion.ALTA, Cambio.Accion.CAMBIO)
        or ahora - (ultima.hasta or ultima.cuando) > RATO
        # Ir a la papelera o volver de ella siempre se ve aparte.
        or "eliminado" in campos or "eliminado" in ultima.campos
    ):
        return False
    if ultima.accion == Cambio.Accion.CAMBIO:
        for nombre, (rotulo, antes, despues) in campos.items():
            if nombre in ultima.campos:
                antes = ultima.campos[nombre][1]
            ultima.campos[nombre] = [rotulo, antes, despues]
    ultima.hasta, ultima.descripcion = ahora, str(objeto)[:300]
    ultima.save(update_fields=["hasta", "descripcion", "campos"])
    return True


def _campos(modelo):
    for campo in modelo._meta.concrete_fields:
        if campo.primary_key or campo.name in INTERNOS:
            continue
        if getattr(campo, "auto_now", False) or getattr(campo, "auto_now_add", False):
            continue
        yield campo


def _crudo(campo, objeto):
    valor = campo.value_from_object(objeto)
    if isinstance(campo, models.FileField):
        return str(valor or "")
    if isinstance(campo, models.JSONField):
        return valor
    try:
        return campo.to_python(valor)
    except Exception:  # valores raros: se comparan tal cual
        return valor


def _nombre(etiqueta, campo):
    nombre = ETIQUETAS.get((etiqueta, campo.name)) or str(campo.verbose_name)
    if campo.name == "expediente":
        nombre = "causa"  # como se lo llama en las pantallas
    return nombre[:1].upper() + nombre[1:]


def _mostrar(campo, objeto, largo):
    valor = _crudo(campo, objeto)
    if valor is None or valor == "":
        return "—"
    if campo.is_relation:
        try:
            texto = str(getattr(objeto, campo.name))
        except Exception:  # lo relacionado ya no está
            texto = f"n.º {valor}"
    elif campo.choices:
        texto = str(dict(campo.flatchoices).get(valor, valor))
    elif isinstance(valor, bool):
        texto = "Sí" if valor else "No"
    elif isinstance(valor, datetime):
        texto = f"{timezone.localtime(valor):%d/%m/%Y %H:%M}"
    elif isinstance(valor, date):
        texto = f"{valor:%d/%m/%Y}"
    elif isinstance(valor, time):
        texto = f"{valor:%H:%M}"
    else:
        texto = str(valor)
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"


def _expediente(etiqueta, objeto):
    if etiqueta == "expedientes.expediente":
        return objeto.pk
    try:
        if etiqueta == "honorarios.pago":
            return objeto.honorario.expediente_id
        if etiqueta == "caducidad.suspension":
            return objeto.control.expediente_id
    except Exception:
        return None
    return getattr(objeto, "expediente_id", None)
