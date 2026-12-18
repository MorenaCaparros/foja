import csv
import io
import tempfile
import zipfile
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from expedientes.models import Documento, Escrito, Expediente
from honorarios.models import PESOS, Honorario, Pago
from modelos.models import Modelo
from personas.models import Persona
from usuarios.models import Usuario

from .exportar import PLANILLAS, exportar, nombre_seguro


class ExportarTests(TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name)
        ajustes = override_settings(MEDIA_ROOT=self.carpeta / "media")
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        Usuario.objects.create_user("abogada", password="clave-de-prueba", rol="abogado")
        self.persona = Persona.objects.create(
            apellido="Inventada", nombre="Persona", telefono="+54 11 0000",
            notas='=HYPERLINK("x")',
        )
        self.causa = Expediente.objects.create(
            caratula='Inventada c/ Otra s/ "daños": prueba?', fuero="civil",
        )
        self.documento = Documento.objects.create(
            expediente=self.causa, titulo="Prueba",
            archivo=SimpleUploadedFile("informe.txt", b"contenido inventado"),
        )
        self.escrito = Escrito.objects.create(
            expediente=self.causa, titulo="Demanda",
            contenido={"ops": [{"insert": "Texto del escrito\n"}]},
        )
        Modelo.objects.create(nombre="Modelo/1", categoria="escrito")
        honorario = Honorario.objects.create(
            persona=self.persona, concepto="Acuerdo", unidad=PESOS, cantidad=Decimal("1000"),
        )
        Pago.objects.create(
            honorario=honorario, pesos=Decimal("250.50"), unidades=Decimal("250.50"),
            fecha=date(2026, 3, 5),
        )

    def zip(self):
        memoria = io.BytesIO()
        self.faltan = exportar(memoria)
        return zipfile.ZipFile(memoria)

    def planilla(self, zf, nombre):
        texto = zf.read(f"planillas/{nombre}.csv").decode("utf-8-sig")
        return list(csv.DictReader(io.StringIO(texto, newline=""), delimiter=";"))

    def test_trae_todas_las_planillas_y_el_leeme(self):
        nombres = self.zip().namelist()
        for nombre, _ in PLANILLAS:
            self.assertIn(f"planillas/{nombre}.csv", nombres)
        for nombre in ("planillas/usuarios.csv", "planillas/registro-de-cambios.csv", "LEEME.txt"):
            self.assertIn(nombre, nombres)

    def test_las_relaciones_y_los_formatos_se_entienden(self):
        zf = self.zip()
        pago = self.planilla(zf, "pagos")[0]
        self.assertEqual(pago["Fecha"], "05/03/2026")
        self.assertEqual(pago["Importe en pesos"], "250,50")
        honorario = self.planilla(zf, "honorarios")[0]
        self.assertEqual(honorario["Quién debe pagar n.º"], str(self.persona.pk))
        self.assertEqual(honorario["Quién debe pagar"], "Inventada, Persona")
        self.assertEqual(honorario["Saldo"], "749,50")
        self.assertEqual(self.planilla(zf, "causas")[0]["Fuero"], "Civil y Comercial")

    def test_los_archivos_y_escritos_estan_donde_dice_la_planilla(self):
        zf = self.zip()
        archivo = self.planilla(zf, "archivos")[0]["Archivo dentro de este ZIP"]
        self.assertEqual(zf.read(archivo), b"contenido inventado")
        escrito = self.planilla(zf, "escritos")[0]["Archivo dentro de este ZIP"]
        with zipfile.ZipFile(io.BytesIO(zf.read(escrito))) as docx:
            self.assertIn("Texto del escrito", docx.read("word/document.xml").decode())
        self.assertTrue(any(n.startswith("modelos/") for n in zf.namelist()))
        for nombre in zf.namelist():
            self.assertFalse(set('<>:"\\|?*') & set(nombre), nombre)
            self.assertLessEqual(len(nombre.split("/")), 3)

    def test_no_salen_claves(self):
        zf = self.zip()
        todo = b"".join(zf.read(n) for n in zf.namelist() if n.endswith(".csv"))
        self.assertNotIn(b"pbkdf2", todo)

    def test_un_texto_no_se_convierte_en_formula(self):
        fila = self.planilla(self.zip(), "personas")[0]
        self.assertEqual(fila["Notas"], "'=HYPERLINK(\"x\")")
        self.assertEqual(fila["Teléfono"], "'+54 11 0000")

    def test_avisa_si_falta_un_archivo_y_sigue(self):
        self.documento.archivo.storage.delete(self.documento.archivo.name)
        zf = self.zip()
        self.assertEqual(len(self.faltan), 1)
        self.assertIn("no están en el disco", zf.read("LEEME.txt").decode("utf-8-sig"))
        self.assertEqual(len(self.planilla(zf, "archivos")), 1)

    def test_nombres_peligrosos(self):
        self.assertEqual(nombre_seguro("../..\\a:b*c. "), ".. .. a b c")
        self.assertEqual(nombre_seguro("???"), "sin nombre")

    def test_comando(self):
        salida = StringIO()
        call_command("exportar", str(self.carpeta), stdout=salida, stderr=StringIO())
        self.assertEqual(len(list(self.carpeta.glob("estudio-datos-*.zip"))), 1)
        self.assertFalse(list(self.carpeta.glob("*.parcial")))
        with self.assertRaises(CommandError):
            call_command("exportar", str(self.carpeta / "no-existe"))
