import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("honorarios", "0002_remove_valorunidad_valor_unico_por_fecha_and_more"),
        ("estudios", "0002_estudio_inicial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="valorunidad",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="honorario",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
        migrations.AlterField(
            model_name="pago",
            name="estudio",
            field=models.ForeignKey(
                editable=False, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="estudios.estudio",
            ),
        ),
    ]
