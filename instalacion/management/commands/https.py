from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config import instalacion
from instalacion import certificado


class Command(BaseCommand):
    help = "Activa o desactiva la conexión cifrada (HTTPS) o crea un certificado nuevo."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("orden", choices=["activar", "desactivar", "certificado-nuevo"])

    def handle(self, *args, orden, **options):
        if not settings.LEX_INSTALADO:
            raise CommandError("Esto es solo para una instalación (ver docs/instalacion.md).")
        datos = settings.LEX_DATOS
        if orden == "desactivar":
            instalacion.guardar(datos, "LEX_HTTPS", "0")
        else:
            if orden == "certificado-nuevo" or not certificado.existe(datos):
                certificado.crear(datos, instalacion.anfitriones())
                self.stdout.write(
                    f"Certificado para instalar en cada PC: {certificado.rutas(datos)[0]}"
                )
            if orden == "activar":
                instalacion.guardar(datos, "LEX_HTTPS", "1")
        self.stdout.write(self.style.SUCCESS(
            "Listo. Apagá el sistema y volvé a abrirlo para que tome el cambio."
        ))
