"""Segunda parte de 0008: se quitan los campos viejos, ya copiados (va aparte porque en
PostgreSQL no se puede cambiar una tabla en la misma transacción en que se modificaron sus datos)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("agenda", "0008_google_por_persona"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="conexiongoogle", name="una_conexion_por_estudio"),
        migrations.RemoveField(model_name="conexiongoogle", name="conectado_por"),
        migrations.AlterField(
            model_name="conexiongoogle", name="usuario",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="conexiones_google",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="borradopendiente", name="conexion",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="borrados",
                to="agenda.conexiongoogle",
            ),
        ),
        migrations.AddConstraint(
            model_name="conexiongoogle",
            constraint=models.UniqueConstraint(fields=("estudio", "usuario"), name="una_conexion_por_persona"),
        ),
        migrations.AddConstraint(
            model_name="enlacegoogle",
            constraint=models.UniqueConstraint(fields=("conexion", "evento"), name="un_enlace_por_calendario"),
        ),
        migrations.AddConstraint(
            model_name="enlacegoogle",
            constraint=models.UniqueConstraint(fields=("conexion", "google_id"), name="google_id_por_calendario"),
        ),
        migrations.AddConstraint(
            model_name="borradopendiente",
            constraint=models.UniqueConstraint(fields=("conexion", "google_id"), name="un_borrado_por_calendario"),
        ),
        migrations.RemoveField(model_name="evento", name="google_id"),
        migrations.RemoveField(model_name="evento", name="google_etag"),
        migrations.RemoveField(model_name="evento", name="google_hash"),
        migrations.RemoveField(model_name="evento", name="google_ultimo"),
        migrations.RemoveField(model_name="evento", name="google_origen"),
        migrations.RemoveField(model_name="evento", name="google_propuesto"),
        migrations.RemoveField(model_name="evento", name="google_borrado"),
    ]
