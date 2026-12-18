import os
import signal
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from instalacion import servicio


class Command(BaseCommand):
    help = "Apaga el sistema en la PC del estudio."
    requires_system_checks = []

    def handle(self, *args, **options):
        if not settings.LEX_INSTALADO:
            raise CommandError("Esto es solo para una instalación (ver docs/instalacion.md).")
        candado = servicio.candado()
        if candado.tomar():
            candado.soltar()
            self.stdout.write("El sistema ya estaba apagado.")
            return
        # El candado está tomado, así que el número anotado es el del servidor en marcha.
        pid = servicio.pid_guardado()
        if pid is None:
            raise CommandError("No se sabe qué proceso apagar. Reiniciar la PC.")
        os.kill(pid, signal.SIGTERM)
        for _ in range(50):
            if candado.tomar():
                candado.soltar()
                self.stdout.write(self.style.SUCCESS("Sistema apagado."))
                return
            time.sleep(0.2)
        raise CommandError("No se pudo apagar el sistema. Reiniciar la PC.")
