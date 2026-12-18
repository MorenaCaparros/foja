from django.db import migrations

from comun.texto import normalizar
from expedientes import extraccion


def indexar(apps, schema_editor):
    """Deja listos para buscar los escritos y adjuntos que ya estaban cargados."""
    for escrito in apps.get_model("expedientes", "Escrito").objects.iterator():
        escrito.texto = extraccion.texto_del_editor(escrito.contenido)
        escrito.busqueda = normalizar(f"{escrito.titulo} {escrito.texto}")
        escrito.save(update_fields=["texto", "busqueda"])
    for documento in apps.get_model("expedientes", "Documento").objects.iterator():
        try:
            with documento.archivo.storage.open(documento.archivo.name, "rb") as archivo:
                documento.texto, documento.texto_estado = extraccion.extraer(
                    archivo, documento.archivo.name,
                )
        except OSError:
            documento.texto, documento.texto_estado = "", extraccion.ERROR
        documento.busqueda = normalizar(
            f"{documento.titulo} {documento.nombre_original} {documento.texto}"
        )
        documento.save(update_fields=["texto", "texto_estado", "busqueda"])


class Migration(migrations.Migration):

    dependencies = [
        ('expedientes', '0007_documento_busqueda_documento_texto_and_more'),
    ]

    operations = [
        migrations.RunPython(indexar, migrations.RunPython.noop),
    ]
