from django.core.management.base import BaseCommand, CommandError

from agenda import feriados
from estudios.consola import agregar_opcion, cada_estudio


class Command(BaseCommand):
    help = "Carga los feriados nacionales de un año. Se puede repetir para tomar cambios."

    def add_arguments(self, parser):
        parser.add_argument("anios", nargs="+", type=int)
        parser.add_argument(
            "--provisorio", action="store_true",
            help="Usar la lista provisoria incluida si el calendario oficial no está publicado.",
        )
        parser.add_argument(
            "--ferias", action="store_true", help="Sumar las ferias judiciales sugeridas.",
        )

        agregar_opcion(parser)

    def handle(self, *args, **options):
        # Cada estudio tiene su copia de los feriados: se actualizan todas.
        for estudio in cada_estudio(options["estudio"]):
            self.stdout.write(f"Estudio {estudio.pk}:")
            self._importar(options)

    def _importar(self, options):
        errores = []
        for anio in options["anios"]:
            try:
                if options["provisorio"]:
                    cantidad = feriados.guardar(anio, feriados.provisorios(anio), feriados.PROVISORIO)
                    detalle = "PROVISORIOS, a confirmar"
                else:
                    dias = feriados.interpretar(feriados.descargar(anio), anio)
                    cantidad = feriados.guardar(anio, dias, feriados.OFICIAL)
                    detalle = "del calendario oficial"
            except feriados.ErrorFeriados as error:
                errores.append(str(error))
                continue
            self.stdout.write(self.style.SUCCESS(f"{anio}: {cantidad} días cargados, {detalle}."))
            if options["ferias"]:
                self.stdout.write(f"Ferias sugeridas agregadas: {feriados.cargar_ferias(anio)}.")
        if errores:
            raise CommandError(" ".join(errores))
