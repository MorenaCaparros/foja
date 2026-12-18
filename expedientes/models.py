import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from estudios.base import DelEstudio

from comun.texto import normalizar

from . import extraccion
from .texto_enriquecido import limpiar

EXTENSIONES_PERMITIDAS = [
    "pdf", "doc", "docx", "odt", "rtf", "txt", "xls", "xlsx", "ods", "csv",
    "jpg", "jpeg", "png", "eml", "msg", "zip", "p7s", "mp3", "m4a", "ogg", "mp4",
]


def ruta_documento(documento, nombre):
    # Nombre aleatorio en disco: evita choques y no expone datos en la ruta.
    extension = Path(nombre).suffix.lower()
    # Una carpeta por estudio; los ya guardados conservan su ruta.
    return f"documentos/e{documento.estudio_id}/{documento.expediente_id}/{uuid.uuid4().hex}{extension}"


def validar_tamano(archivo):
    if archivo.size > settings.LEX_MAX_ADJUNTO_MB * 1024 * 1024:
        raise ValidationError(f"El archivo supera los {settings.LEX_MAX_ADJUNTO_MB} MB.")


class Expediente(DelEstudio):
    class Fuero(models.TextChoices):
        CIVIL = "civil", "Civil y Comercial"
        LABORAL = "laboral", "Laboral"
        FAMILIA = "familia", "Familia"
        PENAL = "penal", "Penal"
        CONTENCIOSO = "contencioso", "Contencioso Administrativo"
        PAZ = "paz", "Justicia de Paz"
        OTRO = "otro", "Otro"

    class Estado(models.TextChoices):
        EXTRAJUDICIAL = "extrajudicial", "Extrajudicial"
        TRAMITE = "tramite", "En trámite"
        PARALIZADO = "paralizado", "Paralizado"
        ARCHIVADO = "archivado", "Archivado"

    caratula = models.CharField("carátula", max_length=300)
    numero = models.CharField("número", max_length=50, blank=True)
    fuero = models.CharField(max_length=20, choices=Fuero.choices)
    departamento_judicial = models.CharField(max_length=80, blank=True)
    juzgado = models.CharField("juzgado o tribunal", max_length=200, blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.TRAMITE)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="expedientes",
    )
    fecha_inicio = models.DateField(null=True, blank=True)
    enlace_mev = models.URLField("enlace a la MEV", max_length=500, blank=True)
    caratula_busqueda = models.TextField(editable=False, default="")
    busqueda = models.TextField(editable=False, default="")
    creado = models.DateTimeField(auto_now_add=True)
    modificado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["caratula"]

    def save(self, *args, **kwargs):
        self.caratula_busqueda = normalizar(self.caratula)
        self.busqueda = normalizar(f"{self.caratula} {self.numero} {self.juzgado}")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "caratula_busqueda", "busqueda"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.numero} - {self.caratula}" if self.numero else self.caratula


class Parte(DelEstudio):
    class Rol(models.TextChoices):
        CLIENTE = "cliente", "Cliente"
        CONTRARIO = "contrario", "Parte contraria"
        LETRADO_CONTRARIO = "letrado_contrario", "Letrado/a de la contraria"
        PERITO = "perito", "Perito"
        TESTIGO = "testigo", "Testigo"
        OTRO = "otro", "Otro"

    expediente = models.ForeignKey(Expediente, on_delete=models.CASCADE, related_name="partes")
    persona = models.ForeignKey(
        "personas.Persona", on_delete=models.PROTECT, related_name="participaciones",
    )
    rol = models.CharField(max_length=20, choices=Rol.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["expediente", "persona", "rol"], name="parte_unica"),
        ]

    def __str__(self):
        return f"{self.persona} ({self.get_rol_display()})"


class Movimiento(DelEstudio):
    expediente = models.ForeignKey(Expediente, on_delete=models.CASCADE, related_name="movimientos")
    fecha = models.DateField()
    # Título propio: los de la MEV ("despacho", "sentencia") no sirven para encontrar nada.
    titulo = models.CharField("título", max_length=200, blank=True)
    palabras_clave = models.CharField(max_length=300, blank=True)
    descripcion = models.TextField("descripción")
    # El escrito propio que se presentó, si el movimiento salió de uno.
    escrito = models.ForeignKey(
        "Escrito", null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="movimientos",
    )
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL,
    )
    creado = models.DateTimeField(auto_now_add=True)
    busqueda = models.TextField(editable=False, default="")

    class Meta:
        ordering = ["-fecha", "-creado"]

    def save(self, *args, **kwargs):
        self.busqueda = normalizar(f"{self.titulo} {self.palabras_clave} {self.descripcion}")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "busqueda"}
        super().save(*args, **kwargs)

    @property
    def encabezado(self):
        """El título propio o, si no tiene, la primera línea del texto."""
        return self.titulo or self.descripcion.strip().partition("\n")[0].strip()

    @property
    def resto(self):
        """Lo que se muestra debajo del encabezado."""
        if self.titulo:
            return self.descripcion.strip()
        return self.descripcion.strip().partition("\n")[2].strip()

    @property
    def claves(self):
        return [c.strip() for c in self.palabras_clave.split(",") if c.strip()]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} - {self.encabezado[:60]}"


def ahora_sin_segundos():
    return timezone.localtime().time().replace(second=0, microsecond=0)


class Escrito(DelEstudio):
    expediente = models.ForeignKey(Expediente, on_delete=models.PROTECT, related_name="escritos")
    titulo = models.CharField("título", max_length=200)
    fecha = models.DateField(default=timezone.localdate)
    hora = models.TimeField(null=True, blank=True, default=ahora_sin_segundos)
    # "contenido" es lo que usa el editor; "html", la versión limpia para ver e imprimir.
    contenido = models.JSONField(default=dict, blank=True, editable=False)
    html = models.TextField(blank=True, editable=False)
    # Sube con cada guardado: permite detectar que otra persona lo cambió.
    version = models.PositiveIntegerField(default=1, editable=False)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    modificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    creado = models.DateTimeField(auto_now_add=True)
    modificado = models.DateTimeField(auto_now=True)
    # Papelera: un escrito no se borra de la base desde las pantallas.
    eliminado = models.DateTimeField(null=True, blank=True, editable=False)
    # Para buscar adentro: el texto tal cual y su versión sin acentos ni mayúsculas.
    texto = models.TextField(blank=True, editable=False)
    busqueda = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["fecha", "hora", "pk"]

    def save(self, *args, **kwargs):
        self.html = limpiar(self.html)
        self.texto = extraccion.texto_del_editor(self.contenido)
        self.busqueda = normalizar(f"{self.titulo} {self.texto}")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "html", "texto", "busqueda"}
        super().save(*args, **kwargs)

    def instantanea(self):
        """El estado actual, todavía sin guardar, para el historial."""
        return VersionEscrito(
            escrito=self, numero=self.version, titulo=self.titulo, contenido=self.contenido,
            html=self.html, autor=self.modificado_por, fecha=self.modificado,
        )

    def __str__(self):
        return self.titulo


# Cada cuánto se aparta una copia mientras alguien escribe, y qué se considera un recorte grande.
PAUSA_ENTRE_VERSIONES = timedelta(minutes=10)
RECORTE_GRANDE = 200


class VersionEscrito(DelEstudio):
    """Cómo estaba un escrito en un momento. Las versiones no se modifican ni se borran solas."""

    class Motivo(models.TextChoices):
        EDICION = "", "Mientras se escribía"
        RESTAURAR = "restaurar", "Antes de recuperar una versión anterior"
        WORD = "word", "Antes de reemplazarlo con un Word"

    escrito = models.ForeignKey(Escrito, on_delete=models.CASCADE, related_name="versiones")
    numero = models.PositiveIntegerField()
    titulo = models.CharField("título", max_length=200)
    contenido = models.JSONField(default=dict)
    html = models.TextField(blank=True)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    fecha = models.DateTimeField("así estaba el")
    motivo = models.CharField(max_length=10, choices=Motivo.choices, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]

    @property
    def texto(self):
        return extraccion.texto_del_editor(self.contenido)

    @classmethod
    def antes_de_editar(cls, anterior, contenido_nuevo, usuario):
        """Aparta `anterior` si conviene, antes de que lo pise un guardado automático.

        Guardar cada pocos segundos llenaría el historial: se aparta la primera vez,
        cuando cambia la persona, tras una pausa, cada tanto mientras se escribe y
        siempre que se borre mucho texto de golpe.
        """
        texto = anterior.texto
        if not texto or anterior.contenido == contenido_nuevo:
            return
        ultima = anterior.escrito.versiones.first()
        if ultima and ultima.contenido == anterior.contenido:
            return
        ahora = timezone.now()
        if (
            ultima is None
            or anterior.autor != usuario
            or ahora - anterior.fecha >= PAUSA_ENTRE_VERSIONES
            or ahora - ultima.creado >= PAUSA_ENTRE_VERSIONES
            or len(texto) - len(extraccion.texto_del_editor(contenido_nuevo)) >= RECORTE_GRANDE
        ):
            anterior.save()

    @classmethod
    def antes_de_reemplazar(cls, escrito, motivo):
        """Antes de cambiar todo el texto se aparta siempre el actual."""
        anterior = escrito.instantanea()
        ultima = escrito.versiones.first()
        if anterior.texto and not (ultima and ultima.contenido == anterior.contenido):
            anterior.motivo = motivo
            anterior.save()


class Documento(DelEstudio):
    expediente = models.ForeignKey(Expediente, on_delete=models.PROTECT, related_name="documentos")
    titulo = models.CharField("título", max_length=200)
    fecha = models.DateField(default=timezone.localdate)
    archivo = models.FileField(
        upload_to=ruta_documento, max_length=255,
        validators=[FileExtensionValidator(EXTENSIONES_PERMITIDAS), validar_tamano],
    )
    nombre_original = models.CharField(max_length=255, editable=False)
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL,
    )
    creado = models.DateTimeField("subido el", auto_now_add=True)
    texto = models.TextField(blank=True, editable=False)
    texto_estado = models.CharField(max_length=15, blank=True, editable=False)
    busqueda = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["-creado"]

    def save(self, *args, **kwargs):
        nuevo = self._state.adding
        if nuevo and not self.nombre_original:
            self.nombre_original = Path(self.archivo.name).name[-255:]
        self.busqueda = normalizar(f"{self.titulo} {self.nombre_original} {self.texto}")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "busqueda"}
        # Lo recién subido se lee de lo que llegó, sin volver a bajarlo (por ejemplo, de Drive).
        subido = self.archivo.file if nuevo and not self.archivo._committed else None
        super().save(*args, **kwargs)
        if nuevo:
            self.indexar(subido)

    def indexar(self, subido=None):
        """Lee el texto del archivo ya guardado y lo deja listo para buscar."""
        try:
            if subido is not None and not getattr(subido, "closed", False):
                subido.seek(0)
                self.texto, self.texto_estado = extraccion.extraer(subido, self.nombre_original)
            else:
                with self.archivo.storage.open(self.archivo.name, "rb") as archivo:
                    self.texto, self.texto_estado = extraccion.extraer(archivo, self.archivo.name)
        except OSError:
            self.texto, self.texto_estado = "", extraccion.ERROR
        self.busqueda = normalizar(f"{self.titulo} {self.nombre_original} {self.texto}")
        type(self).objects.filter(pk=self.pk).update(
            texto=self.texto, texto_estado=self.texto_estado, busqueda=self.busqueda,
        )

    def __str__(self):
        return self.titulo


@receiver(post_delete, sender=Documento)
def borrar_archivo(sender, instance, **kwargs):
    # Recién cuando el borrado queda confirmado en la base.
    archivo = instance.archivo
    transaction.on_commit(lambda: archivo.storage.delete(archivo.name))
