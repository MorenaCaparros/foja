from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from respaldos import servicio


class Command(BaseCommand):
    help = "Crea un backup verificado de la base y los adjuntos."

    def add_arguments(self, parser):
        parser.add_argument("--conservar", type=int, default=30, help="Cantidad a conservar.")

    def handle(self, *args, **options):
        try:
            ruta = self._ejecutar(options["conservar"])
        except Exception as error:
            self._registrar(f"ERROR: {error}")
            raise CommandError(str(error)) from error
        self._registrar(f"OK: {ruta.name}")
        self.stdout.write(self.style.SUCCESS(f"Backup creado: {ruta}"))

    def _ejecutar(self, conservar):
        if conservar < 1:
            raise servicio.ErrorBackup("Hay que conservar al menos un backup.")
        if not settings.LEX_BACKUP_CLAVE:
            self.stderr.write("AVISO: backup SIN CIFRAR. Definí LEX_BACKUP_CLAVE.")
        ruta, faltantes = servicio.crear()
        if settings.LEX_BACKUP_COPIA:
            servicio.copiar_afuera(ruta)
        if faltantes:
            # No se borran backups viejos: pueden tener los archivos que faltan.
            raise servicio.ErrorBackup(
                f"Se creó {ruta.name}, pero faltan adjuntos en el disco: {', '.join(faltantes)}"
            )
        servicio.depurar(ruta.parent, conservar)
        if settings.LEX_BACKUP_COPIA:
            servicio.depurar(settings.LEX_BACKUP_COPIA, conservar)
        else:
            self.stderr.write("AVISO: no hay copia fuera de esta carpeta (LEX_BACKUP_COPIA).")
        return ruta

    def _registrar(self, mensaje):
        try:
            settings.LEX_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            with open(settings.LEX_BACKUP_DIR / "registro.log", "a", encoding="utf-8") as log:
                log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {mensaje}\n")
        except OSError as error:
            self.stderr.write(f"No se pudo escribir el registro: {error}")
