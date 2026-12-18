import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from estudios import actual
from estudios.models import Estudio
from expedientes import datos_inventados
from expedientes.models import Expediente
from personas.models import Persona
from usuarios.models import Usuario

LARGO_MINIMO = 12
ARCHIVO_DE_ACCESO = "acceso-local.txt"  # ignorado por git

ESTUDIO_DEMO = "Estudio de demostración"
VISITA = "visita"

USUARIOS = [
    ("socia", Usuario.Rol.ADMIN, "Socia"),
    ("abogada", Usuario.Rol.ABOGADO, "Abogada"),
    ("procurador", Usuario.Rol.PROCURADOR, "Procurador"),
    ("administrativo", Usuario.Rol.ADMINISTRATIVO, "Administrativo"),
]


class Command(BaseCommand):
    help = "Crea usuarios y datos inventados, en la demo o en una PC de desarrollo."

    def add_arguments(self, parser):
        parser.add_argument(
            "--local", action="store_true",
            help="Cargar en la base de desarrollo, que tiene que estar vacía.",
        )

    def handle(self, *args, **options):
        # Todo lo inventado va a un estudio propio, separado de cualquier otro
        # (salvo que ya haya uno activo, como en los tests).
        estudio = actual._actual.get() or (
            Estudio.objects.filter(nombre=ESTUDIO_DEMO).first()
            or Estudio.objects.create(nombre=ESTUDIO_DEMO, tipo=Estudio.Tipo.EQUIPO)
        )
        with actual.activar(estudio):
            if options["local"]:
                self._local()
            else:
                self._demo()

    def _demo(self):
        if not settings.LEX_DEMO:
            raise CommandError(
                "Solo para la demo (LEX_DEMO=1). En tu PC usá --local. No usar con datos reales."
            )
        if len(settings.LEX_DEMO_CLAVE) < LARGO_MINIMO:
            raise CommandError(f"LEX_DEMO_CLAVE tiene que tener al menos {LARGO_MINIMO} caracteres.")
        visita = settings.LEX_DEMO_VISITA_CLAVE
        if visita and (len(visita) < LARGO_MINIMO or visita == settings.LEX_DEMO_CLAVE):
            raise CommandError(
                f"LEX_DEMO_VISITA_CLAVE tiene que tener al menos {LARGO_MINIMO} caracteres "
                "y ser distinta de LEX_DEMO_CLAVE (la de visita se publica)."
            )
        with transaction.atomic():
            usuarios = self._usuarios(settings.LEX_DEMO_CLAVE)
            self._visita(visita)
            if Expediente.objects.exists():
                self.stdout.write("Ya hay causas: no se agregan datos.")
                return
            # Sin archivos: el disco de la demo se borra en cada reinicio.
            datos_inventados.cargar(usuarios, con_archivos=False)
        self.stdout.write(self.style.SUCCESS("Datos de demostración creados."))

    def _local(self):
        if settings.LEX_DEMO or not settings.DEBUG:
            raise CommandError("--local es solo para desarrollo (LEX_DEBUG=1).")
        if Expediente.objects.exists() or Persona.objects.exists():
            raise CommandError(
                "La base ya tiene causas o personas. No se mezclan datos inventados con otros."
            )
        nombres = [nombre for nombre, _, _ in USUARIOS]
        if Usuario.objects.filter(username__in=nombres).exists():  # en cualquier estudio
            raise CommandError("Ya existen usuarios con esos nombres: no se cambian sus claves.")
        clave = secrets.token_urlsafe(12)
        acceso = settings.BASE_DIR / ARCHIVO_DE_ACCESO
        with transaction.atomic():
            datos_inventados.cargar(self._usuarios(clave), con_archivos=True)
            acceso.write_text(
                "Acceso a los datos inventados, solo en esta PC.\n"
                f"Usuarios: {', '.join(nombres)}\nClave: {clave}\n",
                encoding="utf-8",
            )
        self.stdout.write(self.style.SUCCESS(f"Datos creados. Usuarios y clave en: {acceso}"))

    def _visita(self, clave):
        """Usuario para quien entra desde el portfolio: ve todo como una abogada.

        Sin clave se desactiva (si existía), así sacar la variable corta el acceso.
        """
        usuario = Usuario.miembros.filter(username=VISITA).first()
        if not clave:
            if usuario and usuario.is_active:
                usuario.is_active = False
                usuario.save(update_fields=["is_active"])
            return
        if usuario is None:
            usuario = Usuario.miembros.create(username=VISITA)
        usuario.rol, usuario.first_name, usuario.last_name = Usuario.Rol.ABOGADO, "Visita", "de prueba"
        usuario.is_active = True
        usuario.set_password(clave)
        usuario.save()

    def _usuarios(self, clave):
        usuarios = {}
        for nombre, rol, apellido in USUARIOS:
            usuario, _ = Usuario.miembros.get_or_create(username=nombre)
            usuario.rol, usuario.first_name, usuario.last_name = rol, apellido, "de prueba"
            usuario.set_password(clave)
            usuario.save()
            usuarios[nombre] = usuario
        return usuarios
