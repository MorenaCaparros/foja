"""Carpetas y archivos del estudio en su Google Drive.

Todo corre dentro del estudio activo: la conexión, las carpetas y los permisos son de ese
estudio y de ningún otro.
"""

import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from agenda.google import cifrado
from agenda.google.cliente import ErrorGoogle
from estudios import actual

from .cliente import Drive
from .models import CarpetaDrive, ConexionDrive

log = logging.getLogger(__name__)
LARGO_NOMBRE = 200


class ErrorDrive(ValidationError):
    """Un problema con el Drive que se le muestra a la persona, en el formulario."""


def conexion():
    """La conexión del estudio activo, o None si no conectó su Drive."""
    return ConexionDrive.objects.exclude(token_cifrado="").first()


def _cliente(con):
    try:
        return Drive(cifrado.descifrar(con.token_cifrado))
    except ValueError as error:
        raise ErrorDrive("Hay que volver a conectar el Drive del estudio.") from error


def _traducir(error):
    """Un error de Google como mensaje claro."""
    if error.codigo in ("storageQuotaExceeded", "quotaExceeded"):
        return ErrorDrive("El Drive del estudio está lleno. Liberen espacio o amplíen el plan de Google.")
    if error.codigo == "invalid_grant":
        return ErrorDrive("Se quitó el permiso de Foja en Google. Un admin tiene que volver a conectar el Drive.")
    if error.estado == 404:
        return ErrorDrive("El archivo ya no está en el Drive del estudio (se borró o se desconectó la cuenta).")
    return ErrorDrive(f"No se pudo usar el Drive del estudio. {error}")


def _limpiar(nombre):
    nombre = " ".join(str(nombre).split()).strip(" .") or "Sin nombre"
    return nombre[:LARGO_NOMBRE]


def nombre_de_causa(expediente):
    numero = (expediente.numero or "").replace("/", "-").strip()
    return _limpiar(f"{numero} – {expediente.caratula}" if numero else expediente.caratula)


def nombre_de_persona(persona):
    return _limpiar(str(persona))


def _raiz(con, drive):
    """Crea la primera vez Foja – <estudio>, Causas y Clientes."""
    if con.carpeta_raiz and con.carpeta_causas and con.carpeta_clientes:
        return
    from estudios.models import Estudio

    estudio = Estudio.objects.get(pk=actual.actual_id())
    con.carpeta_raiz = drive.crear_carpeta(_limpiar(f"Foja – {estudio.nombre}"))
    con.carpeta_causas = drive.crear_carpeta("Causas", con.carpeta_raiz)
    con.carpeta_clientes = drive.crear_carpeta("Clientes", con.carpeta_raiz)
    con.save(update_fields=["carpeta_raiz", "carpeta_causas", "carpeta_clientes"])


def _objeto(tipo, objeto_id):
    if tipo == CarpetaDrive.Tipo.CAUSA:
        from expedientes.models import Expediente

        expediente = Expediente.objects.get(pk=objeto_id)
        return nombre_de_causa(expediente)
    from personas.models import Persona

    return nombre_de_persona(Persona.objects.get(pk=objeto_id))


def _carpeta(con, drive, tipo, objeto_id, nueva=False):
    """El id de la carpeta de esa causa o persona; la crea o la renombra si hace falta."""
    _raiz(con, drive)
    nombre = _objeto(tipo, objeto_id)
    carpeta = CarpetaDrive.objects.filter(tipo=tipo, objeto_id=objeto_id).first()
    if carpeta and not nueva:
        if carpeta.nombre != nombre:  # cambió la carátula o el nombre
            try:
                drive.renombrar(carpeta.drive_id, nombre)
                carpeta.nombre = nombre
                carpeta.save(update_fields=["nombre"])
            except ErrorGoogle:
                log.warning("No se pudo renombrar una carpeta de Drive.")
        return carpeta.drive_id
    padre = con.carpeta_causas if tipo == CarpetaDrive.Tipo.CAUSA else con.carpeta_clientes
    drive_id = drive.crear_carpeta(nombre, padre)
    if carpeta:
        carpeta.drive_id, carpeta.nombre = drive_id, nombre
        carpeta.save(update_fields=["drive_id", "nombre"])
    else:
        try:
            with transaction.atomic():
                CarpetaDrive.objects.create(tipo=tipo, objeto_id=objeto_id, drive_id=drive_id, nombre=nombre)
        except IntegrityError:  # otra subida la creó recién
            return CarpetaDrive.objects.get(tipo=tipo, objeto_id=objeto_id).drive_id
    return drive_id


def revisar_antes(total):
    """Antes de subir (en la web): que haya un Drive conectado y lugar para `total` bytes."""
    from django.conf import settings

    if not settings.LEX_ARCHIVOS_EN_DRIVE:
        return
    con = conexion()
    if con is None:
        raise ErrorDrive("Para guardar archivos, un admin tiene que conectar el Google Drive del estudio (Administrar → Google Drive).")
    if con.libre is not None and total > con.libre:
        raise ErrorDrive("No hay espacio suficiente en el Drive del estudio. Liberen espacio o amplíen el plan de Google.")


def subir(tipo, objeto_id, nombre, contenido, mime):
    """Sube el archivo a la carpeta de la causa o persona. Devuelve el id en Drive."""
    con = conexion()
    if con is None:
        raise ErrorDrive("Para guardar archivos, un admin tiene que conectar el Google Drive del estudio.")
    if con.libre is not None and len(contenido) > con.libre:
        raise ErrorDrive("No hay espacio en el Drive del estudio para este archivo.")
    drive = _cliente(con)
    try:
        try:
            carpeta = _carpeta(con, drive, tipo, objeto_id)
            archivo_id = drive.subir(nombre, contenido, mime, carpeta)
        except ErrorGoogle as error:
            if error.estado != 404:
                raise
            # La carpeta se borró desde Drive: se arma de nuevo y se reintenta una vez.
            con.carpeta_raiz = con.carpeta_causas = con.carpeta_clientes = ""
            carpeta = _carpeta(con, drive, tipo, objeto_id, nueva=True)
            archivo_id = drive.subir(nombre, contenido, mime, carpeta)
    except ErrorGoogle as error:
        ConexionDrive.objects.filter(pk=con.pk).update(ultimo_error=str(error)[:500])
        raise _traducir(error) from error
    ConexionDrive.objects.filter(pk=con.pk).update(usado=F("usado") + len(contenido), ultimo_error="")
    return archivo_id


def bajar(archivo_id):
    con = conexion()
    if con is None:
        raise FileNotFoundError("El Drive del estudio no está conectado.")
    try:
        return _cliente(con).bajar(archivo_id)
    except (ErrorGoogle, ErrorDrive) as error:
        raise FileNotFoundError(str(error)) from error


def a_la_papelera(archivo_id):
    con = conexion()
    if con is None:
        return
    try:
        _cliente(con).a_la_papelera(archivo_id)
    except (ErrorGoogle, ErrorDrive):
        log.warning("No se pudo mandar un archivo a la papelera de Drive.")


def revisar_cuota(con):
    """Actualiza el espacio usado y el total. Devuelve la conexión."""
    try:
        usado, limite, cuenta = _cliente(con).cuota()
    except (ErrorGoogle, ErrorDrive) as error:
        con.ultimo_error = str(error)[:500]
        con.save(update_fields=["ultimo_error"])
        return con
    con.usado, con.limite, con.cuota_revisada = usado, limite, timezone.now()
    con.cuenta = cuenta or con.cuenta
    con.ultimo_error = ""
    con.save(update_fields=["usado", "limite", "cuota_revisada", "cuenta", "ultimo_error"])
    return con


def revisar_todas():
    """Desde la tarea programada: la cuota de cada estudio, una vez por día."""
    hace_un_dia = timezone.now() - timedelta(days=1)
    with actual.ninguno():
        pendientes = list(
            ConexionDrive.todos.exclude(token_cifrado="")
            .filter(Q(cuota_revisada__isnull=True) | Q(cuota_revisada__lt=hace_un_dia))
            .values_list("estudio_id", flat=True)
        )
    for estudio_id in pendientes:
        with actual.activar(estudio_id):
            con = conexion()
            if con:
                revisar_cuota(con)
    return len(pendientes)
