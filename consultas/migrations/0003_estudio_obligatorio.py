import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("consultas", "0002_consulta_estudio"),
        ("estudios", "0002_estudio_inicial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="consulta",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
    ]
