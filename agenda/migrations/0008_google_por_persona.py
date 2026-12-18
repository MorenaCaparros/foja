"""Google Calendar pasa de una conexión por estudio a una por persona.

La conexión que había queda como la de quien la conectó, con "todo lo del estudio" (así
sigue funcionando igual), y los datos de sincronización de cada evento pasan a un enlace.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def copiar(apps, schema_editor):
    Conexion = apps.get_model("agenda", "ConexionGoogle")
    Enlace = apps.get_model("agenda", "EnlaceGoogle")
    Evento = apps.get_model("agenda", "Evento")
    Borrado = apps.get_model("agenda", "BorradoPendiente")
    for con in Conexion.objects.all():
        if con.conectado_por_id is None:
            con.delete()  # nadie a quien atribuirla: hay que volver a conectar
            continue
        con.usuario_id, con.alcance = con.conectado_por_id, "todo"
        con.save(update_fields=["usuario", "alcance"])
        Enlace.objects.bulk_create(
            Enlace(
                estudio_id=con.estudio_id, conexion=con, evento=e, google_id=e.google_id,
                etag=e.google_etag, huella=e.google_hash, ultimo=e.google_ultimo,
                origen=e.google_origen, propuesto=e.google_propuesto, borrado=e.google_borrado,
            )
            for e in Evento.objects.filter(estudio_id=con.estudio_id).exclude(google_id="")
        )
        Borrado.objects.filter(estudio_id=con.estudio_id).update(conexion=con)
    Borrado.objects.filter(conexion=None).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("agenda", "0007_estudio_obligatorio"),
        ("estudios", "0004_roles"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1. Lo nuevo, todavía permitiendo vacíos.
        migrations.AddField(
            model_name="conexiongoogle", name="usuario",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="conexiones_google", to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="conexiongoogle", name="alcance",
            field=models.CharField(
                choices=[("mios", "Solo lo que tengo a cargo"), ("todo", "Todo lo del estudio")],
                default="mios", max_length=4,
            ),
        ),
        migrations.CreateModel(
            name="EnlaceGoogle",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("google_id", models.CharField(max_length=1024)),
                ("etag", models.CharField(blank=True, max_length=100)),
                ("huella", models.CharField(blank=True, max_length=64)),
                ("ultimo", models.JSONField(blank=True, null=True)),
                ("origen", models.BooleanField(default=False)),
                ("propuesto", models.JSONField(blank=True, null=True)),
                ("borrado", models.BooleanField(default=False)),
                ("estudio", models.ForeignKey(
                    editable=False, on_delete=django.db.models.deletion.CASCADE,
                    related_name="+", to="estudios.estudio",
                )),
                ("conexion", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="enlaces",
                    to="agenda.conexiongoogle",
                )),
                ("evento", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="enlaces_google",
                    to="agenda.evento",
                )),
            ],
        ),
        migrations.AlterField(
            model_name="borradopendiente", name="google_id",
            field=models.CharField(max_length=1024),
        ),
        migrations.AddField(
            model_name="borradopendiente", name="conexion",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE, related_name="borrados",
                to="agenda.conexiongoogle",
            ),
        ),
        # 2. Copiar.
        migrations.RunPython(copiar, migrations.RunPython.noop),
    ]
