import ctypes
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from instalacion import registros

ESPERA = 90  # segundos; la primera vez hay que crear la base


class Command(BaseCommand):
    help = "Enciende el sistema si hace falta y lo abre en el navegador."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--sin-navegador", action="store_true")

    def handle(self, *args, **options):
        if not settings.LEX_INSTALADO:
            raise CommandError("Esto es solo para una instalación (ver docs/instalacion.md).")
        direccion, otra = _direcciones()
        # Si se cambió HTTPS y todavía no se reinició, el sistema está en la otra.
        if not responde(direccion) and responde(otra):
            direccion = otra
        if not responde(direccion):
            proceso = _encender()
            limite = time.monotonic() + ESPERA
            while not responde(direccion):
                # Si terminó con error no tiene sentido seguir esperando.
                if time.monotonic() > limite or proceso.poll() not in (None, 0):
                    mensaje = (
                        "No se pudo encender el sistema.\n\n"
                        f"El detalle está en:\n{registros.carpeta()}"
                    )
                    if not options["sin_navegador"]:
                        _mostrar(mensaje)
                    raise CommandError(mensaje)
                time.sleep(0.5)
        if not options["sin_navegador"]:
            webbrowser.open(direccion)
        self.stdout.write(f"Sistema encendido en {direccion}")


def _direcciones():
    """Por dónde se entra desde esta PC según los ajustes, y la alternativa."""
    sin_https = f"http://127.0.0.1:{settings.LEX_PUERTO}/"
    con_https = f"http://127.0.0.1:{settings.LEX_PUERTO_LOCAL}/"
    return (con_https, sin_https) if settings.LEX_HTTPS else (sin_https, con_https)


def responde(direccion):
    """¿Contesta nuestro sistema? (y no otro programa en el mismo puerto)"""
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with abridor.open(f"{direccion}ingresar/", timeout=3) as respuesta:
            return "Foja" in respuesta.read().decode("utf-8", errors="replace")
    except OSError:
        return False


def _encender():
    python = Path(sys.executable).with_name("pythonw.exe")
    # Separado: sigue encendido aunque se cierre quien lo abrió.
    separado = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(
        [str(python), str(settings.BASE_DIR / "manage.py"), "servir"],
        cwd=settings.BASE_DIR, creationflags=separado, close_fds=True,
    )


def _mostrar(mensaje):
    ctypes.windll.user32.MessageBoxW(None, mensaje, "Foja", 0x10)
