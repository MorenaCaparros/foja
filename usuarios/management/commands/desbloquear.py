from django.core.management.base import BaseCommand

from usuarios import frenos


class Command(BaseCommand):
    help = "Quita la espera por claves equivocadas, sin esperar los minutos."

    def add_arguments(self, parser):
        parser.add_argument("usuario", nargs="?", help="Sin indicar, se desbloquean todos.")

    def handle(self, *args, **options):
        cantidad = frenos.desbloquear(options["usuario"])
        self.stdout.write(f"Listo: se borraron {cantidad} intentos fallidos.")
