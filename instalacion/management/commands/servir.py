import logging
import socket
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.wsgi import get_wsgi_application

from config import instalacion
from instalacion import certificado, registros, servicio, servidores

registro = logging.getLogger("instalacion")


class Command(BaseCommand):
    help = "Enciende el sistema en la PC del estudio y hace el backup de cada día."
    # La revisión de Django es para quien programa; acá demora el encendido.
    requires_system_checks = []

    def handle(self, *args, **options):
        if not settings.LEX_INSTALADO:
            raise CommandError("Para desarrollar usar runserver (ver README.md).")
        candado = servicio.candado()
        if not candado.tomar():
            self.stdout.write("El sistema ya está encendido.")
            return
        parar = threading.Event()
        try:
            registros.a_archivo()
            servicio.guardar_pid()
            puertos = [settings.LEX_PUERTO]
            if settings.LEX_HTTPS:
                puertos.append(settings.LEX_PUERTO_LOCAL)
            for puerto in puertos:
                if _ocupado(puerto):
                    raise CommandError(f"Otro programa está usando el puerto {puerto}.")
            servicio.preparar()
            # Con "otras PCs" apagado, solo se puede entrar desde esta.
            direccion = "0.0.0.0" if settings.LEX_RED else "127.0.0.1"
            aplicacion = get_wsgi_application()
            threading.Thread(
                target=servicio.backups_diarios, args=(parar,), daemon=True,
            ).start()
            if settings.LEX_HTTPS:
                _cifrado(aplicacion, direccion)
            else:
                registro.info("Encendido en %s:%s", direccion, settings.LEX_PUERTO)
                servidores.sin_cifrar(aplicacion, direccion, settings.LEX_PUERTO)
        except Exception:
            registro.exception("El sistema no pudo seguir encendido")
            raise
        finally:
            parar.set()
            candado.soltar()


def _cifrado(aplicacion, direccion):
    datos = settings.LEX_DATOS
    if not certificado.existe(datos):
        certificado.crear(datos, instalacion.anfitriones())
        registro.warning("Faltaba el certificado y se creó uno: instalarlo en cada PC.")
    _, publico, clave = certificado.rutas(datos)
    seguro = servidores.cifrado(aplicacion, direccion, settings.LEX_PUERTO, publico, clave)
    # Para esta PC (abrir el sistema y la pantalla «Esta PC»): no sale a la red.
    servidores.en_otro_hilo(
        servidores.sin_cifrar, aplicacion, "127.0.0.1", settings.LEX_PUERTO_LOCAL,
    )
    registro.info(
        "Encendido con HTTPS en %s:%s y sin cifrar en 127.0.0.1:%s",
        direccion, settings.LEX_PUERTO, settings.LEX_PUERTO_LOCAL,
    )
    try:
        seguro.serve()
    finally:
        seguro.stop()


def _ocupado(puerto):
    # Windows permite que dos programas escuchen el mismo puerto: hay que mirar antes.
    with socket.socket() as prueba:
        prueba.settimeout(1)
        return prueba.connect_ex(("127.0.0.1", puerto)) == 0
