import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


def _b64(datos):
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


class Command(BaseCommand):
    help = (
        "Genera un par de claves para los avisos (VAPID). Se hace una sola vez: si se "
        "cambian, todos los equipos tienen que volver a activar los avisos."
    )

    def handle(self, *args, **options):
        privada = ec.generate_private_key(ec.SECP256R1())
        numero = privada.private_numbers().private_value.to_bytes(32, "big")
        publica = privada.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
        )
        self.stdout.write("Cargá estas variables en el servidor (nunca en GitHub ni en un chat):\n")
        self.stdout.write(f"LEX_VAPID_PUBLICA={_b64(publica)}")
        self.stdout.write(f"LEX_VAPID_PRIVADA={_b64(numero)}")
        self.stdout.write("LEX_VAPID_CONTACTO=mailto:<un correo de contacto>")
