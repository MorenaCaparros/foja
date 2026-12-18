from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from agenda.google import sync
from estudios.consola import agregar_opcion, cada_estudio


class Command(BaseCommand):
    help = "Sincroniza la agenda con el Google Calendar de cada persona que lo conectó."

    def add_arguments(self, parser):
        agregar_opcion(parser)

    def handle(self, *args, **options):
        if settings.LEX_DEMO:
            raise CommandError("La demo no se conecta con Google.")
        resumenes, errores = sync.sincronizar_todo(lambda: cada_estudio(options["estudio"]))
        for nombre, resumen in resumenes:
            self.stdout.write(self.style.SUCCESS(
                f"{nombre}: " + ", ".join(f"{clave}: {valor}" for clave, valor in resumen.items())
            ))
        if not resumenes and not errores:
            self.stdout.write("Ninguna cuenta conectada para sincronizar.")
        if errores:
            raise CommandError(" ".join(errores))
