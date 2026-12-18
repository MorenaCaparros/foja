"""Todos los datos en formatos que se abren sin este sistema: planillas, Word y archivos.

No es un backup: no sirve para restaurar y sale sin cifrar.
"""

import csv
import io
import re
import shutil
import zipfile
from datetime import date, datetime, time
from decimal import Decimal

from django.db import models
from django.utils import timezone

from agenda.models import DiaInhabil, Evento
from auditoria.models import Cambio
from auditoria.registro import MODELOS
from caducidad.models import Control, Regla, Suspension
from consultas.models import Consulta
from expedientes import word
from expedientes.models import Documento, Escrito, Expediente, Movimiento, Parte
from honorarios.models import Gasto, Honorario, Pago, ValorUnidad
from modelos.models import Modelo
from personas.models import Persona
from plazos.models import Plazo
from usuarios.models import Usuario

# Datos que el sistema calcula solo o que no tienen sentido fuera de él.
INTERNOS = {
    "busqueda", "caratula_busqueda", "texto", "texto_estado", "html", "contenido", "version",
    "google_id", "google_etag", "google_hash", "google_ultimo", "google_origen",
    "google_propuesto", "google_borrado",
}
PLANILLAS = [
    ("causas", Expediente), ("personas", Persona), ("partes", Parte),
    ("movimientos", Movimiento), ("escritos", Escrito), ("archivos", Documento),
    ("agenda", Evento), ("honorarios", Honorario), ("pagos", Pago), ("gastos-de-causa", Gasto),
    ("valores-de-unidades", ValorUnidad), ("consultas", Consulta),
    ("caducidad-controles", Control), ("caducidad-suspensiones", Suspension),
    ("caducidad-reglas", Regla), ("plazos-frecuentes", Plazo),
    ("dias-inhabiles", DiaInhabil), ("modelos", Modelo),
]
# Con estos comienzos una planilla de cálculo toma el texto como fórmula.
COMO_FORMULA = ("=", "+", "-", "@", "\t", "\r")
PROHIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

LEEME = """Copia de los datos del sistema, hecha el {cuando}.

planillas/  Una por tipo de dato (CSV: se abren con Excel, LibreOffice o Google Sheets).
            La columna «N.º» identifica cada fila; las columnas «... n.º» apuntan a ella.
escritos/   Cada escrito en Word, en una carpeta por causa (incluye los de la papelera).
archivos/   Los archivos adjuntos, en una carpeta por causa.
modelos/    Los modelos de escritos en Word.

No incluye las versiones anteriores de los escritos ni las claves de los usuarios.
Un texto que empieza con = + - o @ lleva adelante un apóstrofo, para que la planilla
no lo tome como fórmula.

Esto NO es un backup: no sirve para restaurar el sistema.
NO ESTÁ CIFRADO: tiene todos los datos del estudio. Guardalo en un lugar seguro.
"""


def exportar(destino):
    """Escribe el ZIP en `destino` (ruta o archivo abierto). Devuelve lo que faltó."""
    faltan = []
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        rutas = {
            Documento: _adjuntos(zf, faltan),
            Escrito: _escritos(zf),
            Modelo: _modelos(zf),
        }
        for nombre, modelo in PLANILLAS:
            _planilla(zf, nombre, *_tabla(modelo, rutas.get(modelo)))
        _planilla(zf, "usuarios", *_usuarios())
        _planilla(zf, "registro-de-cambios", *_cambios())
        leeme = LEEME.format(cuando=f"{timezone.localtime():%d/%m/%Y a las %H:%M}")
        if faltan:
            leeme += "\nATENCIÓN: estos archivos figuran en el sistema y no están en el disco:\n"
            leeme += "".join(f"- {linea}\n" for linea in faltan)
        zf.writestr("LEEME.txt", leeme.replace("\n", "\r\n").encode("utf-8-sig"))
    return faltan


def nombre_seguro(texto, largo=60):
    """Sirve como nombre de archivo o carpeta en Windows. Va siempre detrás de un número."""
    limpio = " ".join(PROHIBIDOS.sub(" ", texto).split())
    return limpio[:largo].rstrip(". ") or "sin nombre"


def _carpeta(causa):
    return f"{causa.pk:05d} - {nombre_seguro(causa.caratula, 50)}"


def _adjuntos(zf, faltan):
    rutas = {}
    for documento in Documento.objects.select_related("expediente").order_by("pk").iterator():
        original = documento.nombre_original or documento.archivo.name
        base, punto, extension = original.rpartition(".")
        if not punto:
            base, extension = original, ""
        nombre = nombre_seguro(base) + (f".{nombre_seguro(extension, 10)}" if extension else "")
        ruta = f"archivos/{_carpeta(documento.expediente)}/{documento.pk:05d} - {nombre}"
        try:
            origen = documento.archivo.storage.open(documento.archivo.name, "rb")
        except OSError:
            faltan.append(f"{documento.titulo} ({documento.expediente})")
            rutas[documento.pk] = "(no está en el disco)"
            continue
        with origen, zf.open(ruta, "w", force_zip64=True) as salida:
            shutil.copyfileobj(origen, salida, 1024 * 1024)
        rutas[documento.pk] = ruta
    return rutas


def _escritos(zf):
    rutas = {}
    for escrito in Escrito.objects.select_related("expediente").order_by("pk").iterator():
        papelera = " (papelera)" if escrito.eliminado else ""
        ruta = (
            f"escritos/{_carpeta(escrito.expediente)}/"
            f"{escrito.pk:05d} - {nombre_seguro(escrito.titulo)}{papelera}.docx"
        )
        zf.writestr(ruta, word.a_docx(escrito.contenido))
        rutas[escrito.pk] = ruta
    return rutas


def _modelos(zf):
    rutas = {}
    for modelo in Modelo.objects.order_by("pk"):
        ruta = f"modelos/{modelo.pk:05d} - {nombre_seguro(modelo.nombre)}.docx"
        zf.writestr(ruta, word.a_docx(modelo.contenido))
        rutas[modelo.pk] = ruta
    return rutas


def _tabla(modelo, rutas=None):
    campos = [
        c for c in modelo._meta.concrete_fields
        if not c.primary_key and c.name not in INTERNOS and not isinstance(c, models.FileField)
    ]
    titulos = ["N.º"]
    for campo in campos:
        rotulo = _mayuscula("causa" if campo.name == "expediente" else str(campo.verbose_name))
        titulos += [f"{rotulo} n.º", rotulo] if campo.is_relation else [rotulo]
    if rutas is not None:
        titulos.append("Archivo dentro de este ZIP")
    if modelo is Honorario:
        titulos += ["Pagado", "Saldo"]

    def filas():
        objetos = modelo.objects.order_by("pk").select_related(
            *[c.name for c in campos if c.is_relation]
        )
        if modelo is Honorario:
            objetos = objetos.prefetch_related("pagos")
        for objeto in objetos.iterator(chunk_size=500):
            fila = [objeto.pk]
            for campo in campos:
                if campo.is_relation:
                    relacionado = getattr(objeto, campo.name)
                    if isinstance(relacionado, Usuario):
                        texto = relacionado.get_full_name() or relacionado.username
                    else:
                        texto = "" if relacionado is None else str(relacionado)
                    fila += [getattr(objeto, campo.attname), texto]
                elif campo.choices:
                    fila.append(getattr(objeto, f"get_{campo.name}_display")())
                else:
                    fila.append(getattr(objeto, campo.attname))
            if rutas is not None:
                fila.append(rutas.get(objeto.pk, ""))
            if modelo is Honorario:
                fila += [objeto.pagado, objeto.saldo]
            yield fila

    return titulos, filas()


def _usuarios():
    # Lista cerrada: nunca claves ni permisos.
    filas = (
        [u.pk, u.username, u.first_name, u.last_name, u.email, u.get_rol_display(),
         u.is_active, u.is_superuser]
        for u in Usuario.miembros.order_by("pk")
    )
    return ["N.º", "Usuario", "Nombre", "Apellido", "Correo", "Rol", "Activo",
            "Superusuario"], filas


def _cambios():
    def detalle(cambio):
        partes = []
        for rotulo, antes, despues in cambio.campos.values():
            if antes is None:
                partes.append(f"{rotulo}: se modificó")
            elif cambio.accion == Cambio.Accion.BAJA:
                partes.append(f"{rotulo}: {antes}")
            else:
                partes.append(f"{rotulo}: {antes} → {despues}")
        return "\n".join(partes)

    filas = (
        [c.pk, c.cuando, c.quien, c.get_accion_display(), MODELOS.get(c.modelo, c.modelo),
         c.descripcion, c.expediente_id, detalle(c)]
        for c in Cambio.objects.order_by("pk").iterator(chunk_size=500)
    )
    return ["N.º", "Cuándo", "Quién", "Qué hizo", "Sobre", "Cuál", "Causa n.º",
            "Detalle"], filas


def _planilla(zf, nombre, titulos, filas):
    # Punto y coma y marca UTF-8: así Excel en castellano la abre bien con doble clic.
    with zf.open(f"planillas/{nombre}.csv", "w", force_zip64=True) as salida:
        with io.TextIOWrapper(salida, encoding="utf-8-sig", newline="") as texto:
            planilla = csv.writer(texto, delimiter=";")
            planilla.writerow(titulos)
            for fila in filas:
                planilla.writerow([_celda(valor) for valor in fila])


def _celda(valor):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, Decimal):
        return f"{valor:f}".replace(".", ",")
    if isinstance(valor, datetime):
        return f"{timezone.localtime(valor):%d/%m/%Y %H:%M}"
    if isinstance(valor, date):
        return f"{valor:%d/%m/%Y}"
    if isinstance(valor, time):
        return f"{valor:%H:%M}"
    texto = str(valor)
    return f"'{texto}" if texto.startswith(COMO_FORMULA) else texto


def _mayuscula(texto):
    return texto[:1].upper() + texto[1:]
