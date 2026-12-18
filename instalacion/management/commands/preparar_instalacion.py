import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config import instalacion
from instalacion import registros, servicio


class Command(BaseCommand):
    help = "Deja lista una instalación: base de datos, estilos y ajustes."

    def add_arguments(self, parser):
        parser.add_argument("--red", choices=["si", "no"], help="¿Entran otras PCs de la oficina?")

    def handle(self, *args, **options):
        if not settings.LEX_INSTALADO:
            raise CommandError("Esto es solo para una instalación (ver docs/instalacion.md).")
        registros.a_archivo()
        try:
            if options["red"]:
                instalacion.guardar(
                    settings.LEX_DATOS, "LEX_RED", "1" if options["red"] == "si" else "0",
                )
            resguardo = servicio.preparar()
        except Exception as error:
            logging.getLogger("instalacion").exception("No se pudo preparar la instalación")
            raise CommandError(str(error)) from error
        if resguardo:
            self.stdout.write(f"Antes de actualizar se guardó un backup: {resguardo}")
        self.stdout.write(self.style.SUCCESS(f"Listo. Los datos están en {settings.LEX_DATOS}"))
