"""Lo que hace falta para que el sistema funcione solo en una PC del estudio."""

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.db import connection, connections
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from respaldos import servicio as respaldos

registro = logging.getLogger("instalacion")

CADA_CUANTO = 30 * 60  # segundos entre una revisión del backup y la siguiente
BACKUP_VIEJO = timedelta(days=2)


class Candado:
    """Asegura un solo servidor encendido. Windows lo libera si el proceso se cierra."""

    def __init__(self, ruta):
        self.ruta = Path(ruta)
        self.archivo = None

    def tomar(self):
        import msvcrt  # solo Windows; la demo en la nube no usa esto

        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        archivo = open(self.ruta, "a+b")
        try:
            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            archivo.close()
            return False
        self.archivo = archivo
        return True

    def soltar(self):
        import msvcrt

        if self.archivo:
            self.archivo.seek(0)
            msvcrt.locking(self.archivo.fileno(), msvcrt.LK_UNLCK, 1)
            self.archivo.close()
            self.archivo = None


def candado():
    return Candado(settings.LEX_DATOS / "servidor.lock")


def guardar_pid():
    _archivo_pid().write_text(str(os.getpid()), encoding="utf-8")


def pid_guardado():
    try:
        return int(_archivo_pid().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _archivo_pid():
    return settings.LEX_DATOS / "servidor.pid"


def preparar():
    """Deja la base y los estilos al día. Se puede repetir sin riesgo.

    Si hay datos y la versión nueva cambia la base, primero hace un backup: si el
    backup falla, no se toca nada. Devuelve ese backup, si lo hizo.
    """
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    resguardo = None
    ejecutor = MigrationExecutor(connection)
    hay_datos = bool(ejecutor.loader.applied_migrations)
    if hay_datos and ejecutor.migration_plan(ejecutor.loader.graph.leaf_nodes()):
        resguardo = respaldos.crear(prefijo="previo-actualizar")[0]
        registro.info("Backup previo a actualizar: %s", resguardo)
    call_command("migrate", interactive=False, verbosity=0)
    call_command("collectstatic", interactive=False, clear=True, verbosity=0)
    return resguardo


def falta_el_backup_de_hoy():
    # El nombre del archivo lleva la fecha de la PC.
    hoy = f"backup-{datetime.now():%Y%m%d}-*.zip"
    return not any(Path(settings.LEX_BACKUP_DIR).glob(hoy))


def revisar_backup():
    """Hace el backup del día si todavía no se hizo. Nunca interrumpe al servidor."""
    try:
        if falta_el_backup_de_hoy():
            call_command("backup")
    except Exception:
        registro.exception("No se pudo completar el backup del día")
    finally:
        connections.close_all()


def backups_diarios(parar, cada=CADA_CUANTO):
    """Para correr en un hilo mientras el servidor está encendido."""
    while True:
        revisar_backup()
        if parar.wait(cada):
            return


def ultimo_backup():
    """(cuándo, salió bien, detalle) de la última vez, o None si nunca se hizo."""
    try:
        texto = (Path(settings.LEX_BACKUP_DIR) / "registro.log").read_text(
            encoding="utf-8", errors="replace",
        )
        # Un error largo puede ocupar varias líneas: vale la última que empieza con fecha.
        for linea in reversed(texto.splitlines()):
            try:
                cuando = datetime.strptime(linea[:19], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            resultado = linea[20:]
            return (
                timezone.make_aware(cuando), resultado.startswith("OK:"),
                resultado.partition(": ")[2],
            )
    except OSError:
        pass
    return None


def problema_de_backup():
    """Texto para avisar en pantalla, o None si está todo bien."""
    ultimo = ultimo_backup()
    if ultimo is None:
        return "Todavía no se hizo ningún backup."
    cuando, bien, detalle = ultimo
    if not bien:
        return f"El último backup falló: {detalle}"
    if timezone.now() - cuando > BACKUP_VIEJO:
        return f"El último backup es del {timezone.localtime(cuando):%d/%m/%Y}."
    return None
