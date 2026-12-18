#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    if sys.stdout is None:  # pythonw: sin ventana, lo que se escriba va a un archivo
        _escribir_en_archivo()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


def _escribir_en_archivo():
    from pathlib import Path

    from config import instalacion

    carpeta = instalacion.carpeta_datos(Path(__file__).resolve().parent)
    destino = os.devnull
    if carpeta:
        (carpeta / "registro").mkdir(parents=True, exist_ok=True)
        destino = carpeta / "registro" / "consola.log"
    sys.stdout = sys.stderr = open(destino, "a", encoding="utf-8", buffering=1)


if __name__ == '__main__':
    main()
