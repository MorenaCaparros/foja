from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from estudios.actual import activar
from estudios.consola import agregar_opcion, un_estudio
from respaldos.exportar import exportar


class Command(BaseCommand):
    help = "Exporta los datos de un estudio a un ZIP con planillas, escritos y archivos (sin cifrar)."

    def add_arguments(self, parser):
        parser.add_argument("carpeta", help="Dónde dejar el ZIP.")
        agregar_opcion(parser)

    def handle(self, *args, **options):
        carpeta = Path(options["carpeta"])
        if not carpeta.is_dir():
            raise CommandError(f"No existe la carpeta {carpeta}.")
        destino = carpeta / f"estudio-datos-{datetime.now():%Y%m%d-%H%M%S}.zip"
        parcial = destino.with_name(f"{destino.name}.parcial")
        try:
            with activar(un_estudio(options["estudio"])):
                faltan = exportar(parcial)
            parcial.replace(destino)
        finally:
            parcial.unlink(missing_ok=True)
        if faltan:
            self.stderr.write(f"AVISO: faltan {len(faltan)} archivos en el disco (ver LEEME.txt).")
        self.stderr.write("AVISO: el ZIP no está cifrado y tiene todos los datos.")
        self.stdout.write(self.style.SUCCESS(f"Exportado: {destino}"))
