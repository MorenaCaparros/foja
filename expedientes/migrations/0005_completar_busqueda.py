from django.db import migrations
from django.utils import timezone

from comun.texto import normalizar


def completar(apps, schema_editor):
    """Llena los campos nuevos en lo que ya estaba cargado."""
    for persona in apps.get_model("personas", "Persona").objects.iterator():
        persona.busqueda = normalizar(
            f"{persona.apellido} {persona.nombre} {persona.dni} {persona.cuit}"
        )
        persona.save(update_fields=["busqueda"])
    for causa in apps.get_model("expedientes", "Expediente").objects.iterator():
        causa.caratula_busqueda = normalizar(causa.caratula)
        causa.busqueda = normalizar(f"{causa.caratula} {causa.numero} {causa.juzgado}")
        causa.save(update_fields=["caratula_busqueda", "busqueda"])
    # Los archivos ya subidos toman como fecha el día en que se cargaron.
    for documento in apps.get_model("expedientes", "Documento").objects.iterator():
        documento.fecha = timezone.localtime(documento.creado).date()
        documento.save(update_fields=["fecha"])


class Migration(migrations.Migration):

    dependencies = [
        ('expedientes', '0004_documento_fecha_expediente_busqueda_and_more'),
        ('personas', '0002_persona_busqueda'),
    ]

    operations = [
        migrations.RunPython(completar, migrations.RunPython.noop),
    ]
