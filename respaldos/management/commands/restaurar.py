from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from respaldos import servicio


class Command(BaseCommand):
    help = "Reemplaza la base y los adjuntos por los de un backup. Detener antes el servidor."

    def add_arguments(self, parser):
        parser.add_argument("archivo")
        parser.add_argument("--confirmar", action="store_true", help="Obligatorio.")
        parser.add_argument(
            "--sin-resguardo", action="store_true",
            help="No respaldar el estado actual (solo si la base actual está rota).",
        )

    def handle(self, *args, **options):
        if not options["confirmar"]:
            raise CommandError("Esto reemplaza los datos actuales. Repetí el comando con --confirmar.")
        try:
            resguardo, anterior = servicio.restaurar(
                options["archivo"], resguardar=not options["sin_resguardo"],
            )
        except (servicio.ErrorBackup, OSError) as error:
            raise CommandError(str(error)) from error
        call_command("migrate", interactive=False, verbosity=0)
        self.stdout.write(self.style.SUCCESS("Restauración terminada."))
        if resguardo:
            self.stdout.write(f"Estado anterior guardado en: {resguardo}")
        if anterior:
            self.stdout.write(f"Adjuntos anteriores en: {anterior}")
