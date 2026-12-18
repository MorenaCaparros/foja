import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("caducidad", "0003_remove_regla_regla_unica_control_estudio_and_more"),
        ("estudios", "0002_estudio_inicial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="regla",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="control",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="suspension",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
    ]
