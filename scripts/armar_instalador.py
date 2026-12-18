"""Arma el paquete para la PC del estudio. Ver docs/instalacion.md.

    .venv\\Scripts\\python.exe scripts\\armar_instalador.py

Deja en dist\\ un ZIP portátil y, si está Inno Setup, el instalador .exe.
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIST = RAIZ / "dist"
PAQUETE = DIST / "paquete"

PYTHON_ZIP = "python-3.12.10-embed-amd64.zip"
PYTHON_URL = f"https://www.python.org/ftp/python/3.12.10/{PYTHON_ZIP}"
PYTHON_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"

# Lista cerrada: nada fuera de esto entra al paquete (ni datos, ni claves, ni notas).
CARPETAS = [
    "agenda", "auditoria", "caducidad", "comun", "config", "consultas", "expedientes", "honorarios",
    "instalacion", "liquidaciones", "modelos", "personas", "plazos", "respaldos", "static", "templates", "usuarios",
]
EXTRAS = ["psycopg-binary"]  # el extra [binary] de requirements.txt
IGNORAR = shutil.ignore_patterns("__pycache__", "*.pyc", "tests*.py", "tests")


def main():
    opciones = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opciones.add_argument("--version", default=f"{date.today():%Y.%m.%d}")
    version = opciones.parse_args().version
    if sys.version_info[:2] != (3, 12):
        sys.exit("Usar el Python 3.12 del proyecto: los paquetes tienen que coincidir.")

    shutil.rmtree(PAQUETE, ignore_errors=True)
    if PAQUETE.exists():
        sys.exit(f"No se pudo vaciar {PAQUETE}. ¿Quedó algo abierto desde ahí?")
    armar_python(PAQUETE / "python")
    copiar_programa(PAQUETE / "app")
    for archivo in (RAIZ / "instalador").glob("*.cmd"):
        shutil.copy(archivo, PAQUETE)
    leeme = (RAIZ / "docs" / "instalacion.md").read_text(encoding="utf-8")
    (PAQUETE / "LEEME.txt").write_text(leeme, encoding="utf-8-sig", newline="\r\n")
    comprobar()

    portatil = DIST / f"EstudioJuridico-portatil-{version}.zip"
    comprimir(portatil)
    resultados = [portatil]
    compilador = buscar_inno()
    if compilador:
        resultados.append(compilar(compilador, version))
    else:
        print("No se encontró Inno Setup: no se armó el .exe.")
    for ruta in resultados:
        print(f"{ruta}  ({ruta.stat().st_size / 1_000_000:.1f} MB)")


def armar_python(destino):
    origen = DIST / "descargas" / PYTHON_ZIP
    if not origen.is_file():
        sys.exit(f"Falta {origen}. Bajarlo de {PYTHON_URL}")
    if hashlib.sha256(origen.read_bytes()).hexdigest() != PYTHON_SHA256:
        sys.exit(f"{origen} no es el archivo esperado: volver a bajarlo.")
    with zipfile.ZipFile(origen) as zf:
        zf.extractall(destino)
    # Este archivo define dónde busca módulos: lo propio, los paquetes y el programa.
    (destino / "python312._pth").write_text(
        "python312.zip\n.\nLib\\site-packages\n..\\app\nimport site\n", encoding="ascii",
    )
    paquetes = destino / "Lib" / "site-packages"
    for nombre in dependencias():
        copiar_paquete(metadata.distribution(nombre), paquetes)


def dependencias():
    """Los paquetes de requirements.txt y los que esos necesitan, como están en .venv."""
    pendientes = list(EXTRAS)
    for linea in (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if linea.strip() and not linea.startswith(("#", "-")):
            pendientes.append(nombre_de(linea))
    vistos = set()
    while pendientes:
        nombre = pendientes.pop()
        if nombre in vistos:
            continue
        vistos.add(nombre)
        for requisito in metadata.distribution(nombre).requires or []:
            condicion = requisito.partition(";")[2]
            if "extra" in condicion:
                continue
            otro = nombre_de(requisito)
            try:
                metadata.distribution(otro)
            except metadata.PackageNotFoundError:
                if condicion:  # es para otro sistema o versión de Python
                    continue
                raise
            pendientes.append(otro)
    return sorted(vistos)


def nombre_de(requisito):
    return re.match(r"[A-Za-z0-9._-]+", requisito.strip()).group().lower().replace("_", "-")


def copiar_paquete(distribucion, destino):
    base = Path(distribucion.locate_file("")).resolve()
    for archivo in distribucion.files or []:
        origen = Path(distribucion.locate_file(archivo)).resolve()
        # Los ejecutables de .venv\Scripts quedan afuera: apuntan a esta PC.
        if not origen.is_relative_to(base) or origen.suffix == ".pyc" or not origen.is_file():
            continue
        final = destino / origen.relative_to(base)
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origen, final)


def copiar_programa(destino):
    for carpeta in CARPETAS:
        shutil.copytree(RAIZ / carpeta, destino / carpeta, ignore=IGNORAR)
    shutil.copy(RAIZ / "manage.py", destino)
    (destino / "INSTALADO").write_text(
        "Con este archivo, los datos se guardan fuera de la carpeta del programa.\n",
        encoding="utf-8",
    )


def comprobar():
    """Enciende el paquete lo suficiente para saber que no le falta nada."""
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("LEX_", "PYTHON"))}
    python = PAQUETE / "python" / "python.exe"
    programa = (
        "import django, nh3, pypdf, pyzipper, psycopg, waitress, whitenoise, sqlite3, zoneinfo;"
        "import cheroot.wsgi, cheroot.ssl.builtin, cryptography.x509, segno, ssl;"
        "from cryptography.hazmat.primitives.asymmetric import ec; ec.generate_private_key(ec.SECP256R1());"
        "zoneinfo.ZoneInfo('America/Argentina/Buenos_Aires')"
    )
    with tempfile.TemporaryDirectory() as datos:
        entorno["LEX_DATOS"] = datos
        for argumentos in (["-B", "-c", programa], ["-B", str(PAQUETE / "app" / "manage.py"), "check"]):
            subprocess.run([str(python), *argumentos], env=entorno, check=True, cwd=datos)


def comprimir(destino):
    destino.unlink(missing_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        for ruta in sorted(PAQUETE.rglob("*")):
            if ruta.is_file():
                zf.write(ruta, Path("EstudioJuridico") / ruta.relative_to(PAQUETE))


def buscar_inno():
    carpetas = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
        Path(os.environ.get("ProgramFiles(x86)", "")),
        Path(os.environ.get("ProgramFiles", "")),
    ]
    for carpeta in carpetas:
        ruta = carpeta / "Inno Setup 6" / "ISCC.exe"
        if ruta.is_file():
            return ruta
    return None


def compilar(compilador, version):
    subprocess.run(
        [
            str(compilador), "/Qp", f"/DVersion={version}", f"/DOrigen={PAQUETE}",
            f"/O{DIST}", str(RAIZ / "instalador" / "instalador.iss"),
        ],
        check=True,
    )
    return DIST / f"Instalar-EstudioJuridico-{version}.exe"


if __name__ == "__main__":
    main()
