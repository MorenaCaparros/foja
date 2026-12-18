from django.core.management.base import BaseCommand, CommandError

from notificaciones import envio


class Command(BaseCommand):
    help = "Manda los avisos de agenda que correspondan ahora. No repite los ya mandados."

    def handle(self, *args, **options):
        try:
            enviados = envio.mandar()
        except envio.AvisosNoConfigurados as error:
            raise CommandError(str(error)) from error
        envio.limpiar()
        self.stdout.write(f"Avisos mandados: {enviados}")
