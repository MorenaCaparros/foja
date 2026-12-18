from django.core.management.base import BaseCommand, CommandError

from respaldos import servicio


class Command(BaseCommand):
    help = "Comprueba que un backup se pueda leer completo."

    def add_arguments(self, parser):
        parser.add_argument("archivo")

    def handle(self, *args, **options):
        try:
            manifiesto = servicio.verificar(options["archivo"])
        except servicio.ErrorBackup as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Backup correcto: {len(manifiesto['archivos'])} archivos."))
