from django.db import migrations

from comun.texto import normalizar


def completar(apps, schema_editor):
    """Los movimientos ya cargados pasan a buscarse sin acentos ni mayúsculas."""
    for movimiento in apps.get_model("expedientes", "Movimiento").objects.iterator():
        movimiento.busqueda = normalizar(movimiento.descripcion)
        movimiento.save(update_fields=["busqueda"])


class Migration(migrations.Migration):

    dependencies = [
        ("expedientes", "0009_movimiento_busqueda_movimiento_palabras_clave_and_more"),
    ]

    operations = [
        migrations.RunPython(completar, migrations.RunPython.noop),
    ]
