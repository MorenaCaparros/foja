from django.conf import settings
from django.db import connections
from django.db.models.signals import post_migrate, post_save
from django.dispatch import receiver

from . import semillas
from .models import Estudio


@receiver(post_save, sender=Estudio)
def estudio_nuevo(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        semillas.sembrar(instance)


@receiver(post_migrate)
def cerrar_tablas_a_la_api(sender, using="default", **kwargs):
    """En la web la base está en Supabase, que publica una API sobre el esquema `public`.

    Foja no la usa: entra como dueña de las tablas, que no queda limitada por estas reglas.
    Con la seguridad por fila prendida y sin reglas, esa API no ve ni cambia nada, también
    en las tablas que sumen migraciones futuras.
    """
    if not settings.LEX_WEB or connections[using].vendor != "postgresql":
        return
    with connections[using].cursor() as cursor:
        cursor.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND NOT rowsecurity"
        )
        for (tabla,) in cursor.fetchall():
            cursor.execute(f'ALTER TABLE public."{tabla}" ENABLE ROW LEVEL SECURITY')
