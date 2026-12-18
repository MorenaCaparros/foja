"""Instalación en una PC del estudio: dónde están los datos y los ajustes.

Se usa antes de cargar Django, así que no puede depender de él.
"""

import os
import secrets
import socket
from pathlib import Path

MARCA = "INSTALADO"  # archivo que el armado del paquete deja junto a manage.py
ARCHIVO = "ajustes.env"
PUERTO = 8350  # el mismo que abre en el firewall instalador/instalador.iss

ENCABEZADO = """\
# Ajustes del sistema. Se leen al encender.
# LEX_BACKUP_CLAVE abre los backups: anotarla tambien FUERA de esta PC.
"""


def carpeta_datos(base_dir):
    """La carpeta de datos, o None si es una copia de desarrollo."""
    if os.environ.get("LEX_DATOS"):
        return Path(os.environ["LEX_DATOS"])
    if (Path(base_dir) / MARCA).exists():
        local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(local) / "EstudioJuridico"
    return None


def activar(base_dir):
    """Si es una instalación, crea la primera vez los ajustes y los pasa al entorno."""
    carpeta = carpeta_datos(base_dir)
    if carpeta is None:
        return None
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / ARCHIVO
    try:
        # "x": nunca pisa las claves de una instalación anterior.
        with open(archivo, "x", encoding="utf-8") as nuevo:
            nuevo.write(
                f"{ENCABEZADO}LEX_SECRET_KEY={secrets.token_urlsafe(50)}\n"
                f"LEX_BACKUP_CLAVE={_clave_legible()}\n"
                f"LEX_PUERTO={PUERTO}\n"
                "LEX_RED=0\n"
            )
    except FileExistsError:
        pass
    for clave, valor in leer(carpeta).items():
        os.environ.setdefault(clave, valor)
    return carpeta


def leer(carpeta):
    valores = {}
    # utf-8-sig: el Bloc de notas puede agregar una marca al principio.
    for linea in (carpeta / ARCHIVO).read_text(encoding="utf-8-sig").splitlines():
        clave, separador, valor = linea.strip().partition("=")
        if separador and clave.startswith("LEX_"):
            valores[clave.strip()] = valor.strip()
    return valores


def guardar(carpeta, clave, valor):
    """Cambia un ajuste conservando el resto del archivo."""
    if not clave.startswith("LEX_") or "\n" in valor or "\r" in valor:
        raise ValueError("Ajuste no válido.")
    archivo = carpeta / ARCHIVO
    lineas = archivo.read_text(encoding="utf-8-sig").splitlines()
    nueva = f"{clave}={valor}"
    for numero, linea in enumerate(lineas):
        if linea.strip().partition("=")[0].strip() == clave:
            lineas[numero] = nueva
            break
    else:
        lineas.append(nueva)
    parcial = archivo.with_name(f"{ARCHIVO}.parcial")
    parcial.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    parcial.replace(archivo)
    os.environ[clave] = valor


def direcciones():
    """Nombre de la PC y sus direcciones en la red local."""
    nombre = socket.gethostname()
    try:
        datos = socket.getaddrinfo(nombre, None, socket.AF_INET)
    except OSError:
        datos = []
    return nombre, sorted({d[4][0] for d in datos if not d[4][0].startswith("127.")})


def anfitriones():
    """Con qué nombres se acepta que entren al sistema."""
    nombre, ips = direcciones()
    return ["localhost", "127.0.0.1", nombre, f"{nombre}.local", *ips]


def _clave_legible():
    # Sin letras ni números que se confundan al copiarla a mano.
    letras = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(letras) for _ in range(5)) for _ in range(5))
