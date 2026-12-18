import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("plazos", "0003_remove_plazo_plazo_unico_plazo_estudio_and_more"),
        ("estudios", "0002_estudio_inicial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="plazo",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
    ]
