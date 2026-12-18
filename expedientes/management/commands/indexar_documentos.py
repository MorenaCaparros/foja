from collections import Counter

from django.core.management.base import BaseCommand

from estudios.consola import agregar_opcion, cada_estudio
from expedientes.models import Documento


class Command(BaseCommand):
    help = "Lee el texto de los adjuntos para poder buscar adentro."

    def add_arguments(self, parser):
        parser.add_argument(
            "--todos", action="store_true", help="Volver a leer también los ya leídos.",
        )
        agregar_opcion(parser)

    def handle(self, *args, **options):
        resumen = Counter()
        for _ in cada_estudio(options["estudio"]):
            documentos = Documento.objects.all()
            if not options["todos"]:
                documentos = documentos.filter(texto_estado="")
            for documento in documentos.iterator():
                documento.indexar()
                resumen[documento.texto_estado] += 1
        detalle = ", ".join(f"{estado}: {n}" for estado, n in sorted(resumen.items()))
        self.stdout.write(self.style.SUCCESS(f"Leídos {sum(resumen.values())}. {detalle}"))
