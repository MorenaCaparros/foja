"""Backups de la base de datos y los adjuntos en un solo ZIP, con verificación."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zlib
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath

import pyzipper
from django.conf import settings
from django.db import DatabaseError, connection

from expedientes.models import Documento

MANIFIESTO = "manifiesto.json"
VOLCADOS = {"sqlite": "db.sqlite3", "postgresql": "db.dump"}
BLOQUE = 1024 * 1024


class ErrorBackup(Exception):
    pass


def crear(prefijo="backup"):
    """Crea y verifica un backup. Devuelve (ruta, adjuntos que faltan en el disco)."""
    destino = Path(settings.LEX_BACKUP_DIR)
    destino.mkdir(parents=True, exist_ok=True)
    nombre = f"{prefijo}-{datetime.now():%Y%m%d-%H%M%S-%f}.zip"
    final, parcial = destino / nombre, destino / f"{nombre}.parcial"
    media = Path(settings.MEDIA_ROOT)
    try:
        with tempfile.TemporaryDirectory() as temporal:
            volcado = Path(temporal) / VOLCADOS[_motor()]
            _volcar_base(volcado)
            # Después del volcado, para incluir todo lo que la base referencia.
            archivos = {volcado.name: volcado}
            if media.is_dir():
                for ruta in sorted(media.rglob("*")):
                    if ruta.is_file() and not ruta.is_symlink():
                        archivos[f"media/{ruta.relative_to(media).as_posix()}"] = ruta
            faltantes = [d for d in _adjuntos_en_base() if f"media/{d}" not in archivos]
            _escribir_zip(parcial, archivos)
        verificar(parcial)
        parcial.replace(final)
    finally:
        parcial.unlink(missing_ok=True)
    return final, faltantes


def verificar(ruta, extraer_en=None):
    """Comprueba que cada archivo se pueda leer y coincida. Opcionalmente extrae."""
    try:
        with _abrir(ruta) as zf:
            manifiesto = json.loads(zf.read(MANIFIESTO))
            volcado = VOLCADOS.get(manifiesto.get("motor"))
            if volcado not in manifiesto.get("archivos", {}):
                raise ErrorBackup("El backup no contiene la base de datos.")
            for nombre, esperado in manifiesto["archivos"].items():
                _validar_nombre(nombre, volcado)
                salida = None
                if extraer_en:
                    salida = Path(extraer_en) / nombre
                    salida.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(nombre) as origen:
                    if _copiar_con_hash(origen, salida) != esperado:
                        raise ErrorBackup(f"Archivo dañado: {nombre}")
            return manifiesto
    except ErrorBackup:
        raise
    except (OSError, KeyError, ValueError, RuntimeError, zlib.error, pyzipper.BadZipFile) as error:
        raise ErrorBackup(
            f"No se pudo leer el backup (¿clave incorrecta o archivo dañado?): {error}"
        ) from error


def copiar_afuera(ruta):
    """Copia al segundo destino. Solo backups cifrados salen de la carpeta local."""
    if not settings.LEX_BACKUP_CLAVE:
        raise ErrorBackup("No se copia sin cifrar: definí LEX_BACKUP_CLAVE.")
    destino = Path(settings.LEX_BACKUP_COPIA)
    # No se crea: si el disco externo no está conectado, tiene que fallar.
    if not destino.is_dir():
        raise ErrorBackup(f"No se encuentra la carpeta de copia: {destino}")
    parcial = destino / f"{ruta.name}.parcial"
    try:
        shutil.copyfile(ruta, parcial)
        verificar(parcial)
        parcial.replace(destino / ruta.name)
    finally:
        parcial.unlink(missing_ok=True)


def depurar(carpeta, conservar):
    """Deja los últimos `conservar` backups comunes. No toca los previos a restaurar."""
    if conservar < 1:
        raise ErrorBackup("Hay que conservar al menos un backup.")
    viejos = sorted(Path(carpeta).glob("backup-*.zip"))[:-conservar]
    for ruta in viejos:
        ruta.unlink()


def restaurar(ruta, resguardar=True):
    """Reemplaza la base y los adjuntos. El servidor tiene que estar detenido.

    Devuelve (backup del estado anterior, carpeta con los adjuntos anteriores).
    """
    media = Path(settings.MEDIA_ROOT)
    marca = f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    nueva = media.with_name(f"{media.name}.nueva-{marca}")
    anterior = media.with_name(f"{media.name}.anterior-{marca}")
    with tempfile.TemporaryDirectory() as temporal:
        manifiesto = verificar(ruta, extraer_en=temporal)
        if manifiesto["motor"] != _motor():
            raise ErrorBackup(
                f"El backup es de {manifiesto['motor']} y la base actual es {_motor()}."
            )
        resguardo = crear(prefijo="previo")[0] if resguardar else None
        try:
            extraidos = Path(temporal) / "media"
            if extraidos.is_dir():
                shutil.copytree(extraidos, nueva)
            else:
                nueva.mkdir(parents=True)
            _restaurar_base(Path(temporal) / VOLCADOS[_motor()])
            if media.exists():
                media.rename(anterior)
            nueva.rename(media)
        finally:
            shutil.rmtree(nueva, ignore_errors=True)
    return resguardo, anterior if anterior.exists() else None


def _motor():
    if connection.vendor not in VOLCADOS:
        raise ErrorBackup(f"Base de datos no soportada: {connection.vendor}")
    return connection.vendor


def _adjuntos_en_base():
    try:
        return list(Documento.objects.values_list("archivo", flat=True))
    except DatabaseError:  # base nueva, todavía sin tablas
        return []


def _volcar_base(destino):
    if _motor() == "postgresql":
        _postgres("pg_dump", "--format=custom", f"--file={destino}")
        return
    connection.ensure_connection()
    with closing(sqlite3.connect(destino)) as copia:
        connection.connection.backup(copia)
        if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ErrorBackup("La base de datos no pasa el control de integridad.")


def _restaurar_base(volcado):
    if _motor() == "postgresql":
        connection.close()
        _postgres(
            "pg_restore", "--clean", "--if-exists", "--no-owner", "--single-transaction",
            str(volcado), destino_con="--dbname",
        )
        return
    connection.ensure_connection()
    with closing(sqlite3.connect(volcado)) as origen:
        origen.backup(connection.connection)


def _postgres(programa, *argumentos, destino_con=None):
    ejecutable = shutil.which(programa, path=settings.LEX_PG_BIN or None)
    if not ejecutable:
        raise ErrorBackup(f"No se encontró {programa}. Definí LEX_PG_BIN.")
    base = connection.settings_dict
    comando = [ejecutable, "--no-password", *argumentos]
    # pg_dump recibe la base como argumento final; pg_restore, con --dbname.
    if destino_con:
        comando.insert(1, f"{destino_con}={base['NAME']}")
    else:
        comando.append(base["NAME"])
    entorno = {
        **os.environ,
        "PGHOST": str(base["HOST"]), "PGPORT": str(base["PORT"]),
        "PGUSER": str(base["USER"]), "PGPASSWORD": str(base["PASSWORD"]),
    }
    resultado = subprocess.run(comando, env=entorno, capture_output=True, text=True, errors="replace")
    if resultado.returncode != 0:
        raise ErrorBackup(f"{programa} falló: {resultado.stderr.strip()}")


def _abrir(ruta, modo="r"):
    clave = settings.LEX_BACKUP_CLAVE
    opciones = {"compression": pyzipper.ZIP_DEFLATED}
    if modo == "w" and clave:
        opciones["encryption"] = pyzipper.WZ_AES
    zf = pyzipper.AESZipFile(ruta, modo, **opciones)
    if clave:
        zf.setpassword(clave.encode())
    return zf


def _escribir_zip(ruta, archivos):
    hashes = {}
    with _abrir(ruta, "w") as zf:
        for nombre, origen in archivos.items():
            with open(origen, "rb") as entrada, zf.open(nombre, "w", force_zip64=True) as salida:
                resumen = hashlib.sha256()
                while bloque := entrada.read(BLOQUE):
                    resumen.update(bloque)
                    salida.write(bloque)
                hashes[nombre] = resumen.hexdigest()
        zf.writestr(MANIFIESTO, json.dumps({"motor": _motor(), "archivos": hashes}))


def _copiar_con_hash(origen, salida):
    resumen = hashlib.sha256()
    destino = open(salida, "wb") if salida else None
    try:
        while bloque := origen.read(BLOQUE):
            resumen.update(bloque)
            if destino:
                destino.write(bloque)
    finally:
        if destino:
            destino.close()
    return resumen.hexdigest()


def _validar_nombre(nombre, volcado):
    """Evita que un ZIP manipulado escriba fuera de la carpeta de extracción."""
    partes = PurePosixPath(nombre).parts
    es_adjunto = (
        len(partes) > 1 and partes[0] == "media"
        and ".." not in partes and "\\" not in nombre and ":" not in nombre
    )
    if nombre != volcado and not es_adjunto:
        raise ErrorBackup(f"Ruta no permitida en el backup: {nombre}")
