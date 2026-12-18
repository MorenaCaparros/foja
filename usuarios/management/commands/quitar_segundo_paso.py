from django.core.management.base import BaseCommand, CommandError

from usuarios import segundo_paso
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Quita la verificación en dos pasos a quien perdió el teléfono y los códigos."

    def add_arguments(self, parser):
        parser.add_argument("usuario")

    def handle(self, *args, usuario, **options):
        cuenta = Usuario.objects.filter(username__iexact=usuario).first()
        if not cuenta:
            raise CommandError("No existe ese usuario.")
        segundo_paso.quitar(cuenta)
        self.stdout.write(f"Listo: {cuenta.username} entra solo con la clave.")
