"""Crea un estudio de prueba con datos inventados y su admin, en la plataforma web.

Uso (desde tu PC, apuntando a la base de la web; la clave la escribís vos, no se muestra):

    manage.py estudio_de_prueba --usuario prueba --email prueba@gmail.com --nombre Ana --apellido Prueba

Con --email de una cuenta de Google también se puede ingresar con Google. Arma un equipo:
la persona indicada como admin (a cargo de casi todo) y tres personas inventadas (abogada,
procurador y administrativo) que no pueden ingresar, para que se vea la agenda repartida. Los archivos
de ejemplo se suman desde Administrar → Google Drive, una vez conectado el Drive.
"""

import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from estudios import actual
from estudios.models import Estudio
from expedientes import datos_inventados
from usuarios.models import Usuario

EQUIPO = [
    ("abogada", Usuario.Rol.ABOGADO, "Laura", "Abogada (ejemplo)"),
    ("procurador", Usuario.Rol.PROCURADOR, "Pablo", "Procurador (ejemplo)"),
    ("administrativo", Usuario.Rol.ADMINISTRATIVO, "Marta", "Administrativa (ejemplo)"),
]


class Command(BaseCommand):
    help = "Crea un estudio de prueba con datos inventados y su admin."

    def add_arguments(self, parser):
        parser.add_argument("--usuario", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--nombre", default="")
        parser.add_argument("--apellido", default="")
        parser.add_argument("--estudio", default="Estudio de prueba (datos inventados)")
        parser.add_argument("--sin-clave", action="store_true", help="Solo ingresará con Google.")

    def handle(self, *args, **o):
        with actual.ninguno():
            if Usuario.objects.filter(username__iexact=o["usuario"]).exists():
                raise CommandError("Ya existe un usuario con ese nombre.")
            if Estudio.objects.filter(nombre=o["estudio"]).exists():
                raise CommandError("Ya existe un estudio con ese nombre: elegí otro con --estudio.")
        clave = None if o["sin_clave"] else self._pedir_clave(o["usuario"])
        with transaction.atomic():
            estudio = Estudio.objects.create(nombre=o["estudio"], tipo=Estudio.Tipo.EQUIPO)
            with actual.activar(estudio):
                admin = Usuario(
                    username=o["usuario"], email=o["email"], first_name=o["nombre"],
                    last_name=o["apellido"], correo_confirmado=True,
                )
                admin.set_password(clave) if clave else admin.set_unusable_password()
                admin.rol = Usuario.Rol.ADMIN
                admin.save()
                # La mayoría de las causas y vencimientos quedan a cargo de quien prueba.
                usuarios = {}
                for clave_equipo, rol, nombre, apellido in EQUIPO:
                    persona = Usuario(
                        username=f"{o['usuario']}-{clave_equipo}"[:150], first_name=nombre, last_name=apellido,
                    )
                    persona.set_unusable_password()  # inventada: no ingresa
                    persona.rol = rol
                    persona.save()
                    usuarios[clave_equipo] = persona
                usuarios["abogada"] = admin
                datos_inventados.cargar(usuarios, con_archivos=False)
        self.stdout.write(self.style.SUCCESS(
            f"Listo: «{estudio.nombre}» con datos inventados. Ingresá como {admin.username}"
            f"{' con Google' if not clave else ''}. Te va a pedir activar la verificación en dos pasos."
        ))

    def _pedir_clave(self, usuario):
        for _ in range(3):
            clave = getpass.getpass("Clave nueva (no se muestra): ")
            if clave != getpass.getpass("Repetila: "):
                self.stderr.write("No coinciden.")
                continue
            try:
                validate_password(clave, Usuario(username=usuario))
            except ValidationError as error:
                self.stderr.write(" ".join(error.messages))
                continue
            return clave
        raise CommandError("No se creó nada.")
