import json
import shutil
import tempfile
from io import StringIO
from pathlib import Path

import pyzipper
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TransactionTestCase, override_settings

from comun.pruebas import estudio_de_prueba
from estudios import actual

from expedientes.models import Documento, Expediente
from personas.models import Persona

from . import servicio


class BackupTests(TransactionTestCase):
    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.raiz, ignore_errors=True)
        # Estos tests vacían la base al terminar: se vuelve a crear el estudio de prueba.
        self.addCleanup(actual.soltar, actual.fijar(estudio_de_prueba()))
        self.ajustar(
            MEDIA_ROOT=self.raiz / "media", LEX_BACKUP_DIR=self.raiz / "backups",
            LEX_BACKUP_COPIA="", LEX_BACKUP_CLAVE="",
        )
        Persona.objects.create(apellido="Original")
        expediente = Expediente.objects.create(caratula="Causa", fuero="civil")
        self.documento = Documento.objects.create(
            expediente=expediente, titulo="Demanda",
            archivo=SimpleUploadedFile("demanda.pdf", b"contenido original"),
        )
        self.ruta_adjunto = Path(self.documento.archivo.path)

    def ajustar(self, **valores):
        ajustes = override_settings(**valores)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def backup(self):
        call_command("backup", stdout=StringIO(), stderr=StringIO())
        return sorted((self.raiz / "backups").glob("backup-*.zip"))[-1]

    def test_restaurar_recupera_datos_y_adjuntos(self):
        ruta = self.backup()
        Persona.objects.all().delete()
        Persona.objects.create(apellido="Posterior")
        self.ruta_adjunto.write_bytes(b"pisado")

        resguardo, anterior = servicio.restaurar(ruta)

        self.assertEqual([p.apellido for p in Persona.objects.all()], ["Original"])
        self.assertEqual(self.ruta_adjunto.read_bytes(), b"contenido original")
        self.assertTrue(resguardo.exists())
        self.assertTrue(anterior.is_dir())

    def test_backup_cifrado_exige_la_clave_correcta(self):
        self.ajustar(LEX_BACKUP_CLAVE="clave-larga-de-prueba")
        ruta = self.backup()
        servicio.verificar(ruta)
        for clave in ("otra", ""):
            with self.subTest(clave=clave), override_settings(LEX_BACKUP_CLAVE=clave):
                with self.assertRaises(servicio.ErrorBackup):
                    servicio.verificar(ruta)

    def test_detecta_un_archivo_danado(self):
        ruta = self.backup()
        datos = bytearray(ruta.read_bytes())
        datos[len(datos) // 3] ^= 0xFF
        ruta.write_bytes(datos)
        with self.assertRaises(servicio.ErrorBackup):
            servicio.verificar(ruta)

    def test_un_backup_invalido_no_modifica_nada(self):
        malo = self.raiz / "malo.zip"
        malo.write_bytes(b"no es un zip")
        with self.assertRaises(CommandError):
            call_command("restaurar", str(malo), confirmar=True)
        self.assertEqual(Persona.objects.count(), 1)
        self.assertEqual(self.ruta_adjunto.read_bytes(), b"contenido original")

    def test_restaurar_exige_confirmacion(self):
        with self.assertRaises(CommandError):
            call_command("restaurar", str(self.backup()))

    def test_rechaza_rutas_fuera_de_la_carpeta(self):
        ruta = self.raiz / "trampa.zip"
        manifiesto = {"motor": "sqlite", "archivos": {"db.sqlite3": "x", "media/../../fuera": "x"}}
        with pyzipper.AESZipFile(ruta, "w") as zf:
            zf.writestr("db.sqlite3", b"")
            zf.writestr("manifiesto.json", json.dumps(manifiesto))
        for nombre in ("media/../../fuera", "/etc/x", "media/C:/x", "otro.txt"):
            with self.subTest(nombre=nombre), self.assertRaises(servicio.ErrorBackup):
                servicio._validar_nombre(nombre, "db.sqlite3")
        with self.assertRaises(servicio.ErrorBackup):
            servicio.verificar(ruta)

    def test_conserva_solo_los_ultimos(self):
        for _ in range(3):
            call_command("backup", conservar=2, stdout=StringIO(), stderr=StringIO())
        self.assertEqual(len(list((self.raiz / "backups").glob("backup-*.zip"))), 2)

    def test_avisa_si_falta_un_adjunto_y_no_borra_backups_viejos(self):
        primero = self.backup()
        self.ruta_adjunto.unlink()
        with self.assertRaises(CommandError):
            call_command("backup", conservar=1, stdout=StringIO(), stderr=StringIO())
        self.assertTrue(primero.exists())
        self.assertIn("ERROR", (self.raiz / "backups" / "registro.log").read_text("utf-8"))

    def test_no_copia_afuera_sin_cifrar(self):
        copia = self.raiz / "copia"
        copia.mkdir()
        self.ajustar(LEX_BACKUP_COPIA=str(copia))
        with self.assertRaises(CommandError):
            self.backup()
        self.assertEqual(list(copia.iterdir()), [])

    def test_copia_cifrada_al_segundo_destino(self):
        copia = self.raiz / "copia"
        copia.mkdir()
        self.ajustar(LEX_BACKUP_COPIA=str(copia), LEX_BACKUP_CLAVE="clave-larga-de-prueba")
        ruta = self.backup()
        servicio.verificar(copia / ruta.name)

    def test_falla_si_el_segundo_destino_no_existe(self):
        self.ajustar(LEX_BACKUP_COPIA=str(self.raiz / "no-conectado"), LEX_BACKUP_CLAVE="clave")
        with self.assertRaises(CommandError):
            self.backup()
