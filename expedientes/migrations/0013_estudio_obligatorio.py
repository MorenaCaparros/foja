import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0012_documento_estudio_escrito_estudio_expediente_estudio_and_more"),
        ("estudios", "0002_estudio_inicial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="expediente",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="parte",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="movimiento",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="escrito",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="versionescrito",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="documento",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
    ]
