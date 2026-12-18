"""Lo que ya había (de la versión para una sola PC) pasa a un estudio "Estudio 1".

En una base nueva no hace nada: los estudios se crean al registrarse.
Los planes de caducidad y plazos que cargan migraciones anteriores también se asignan acá.
"""

from django.db import migrations

MODELOS = [('agenda', 'DiaInhabil'), ('agenda', 'Evento'), ('agenda', 'ConexionGoogle'), ('agenda', 'BorradoPendiente'), ('auditoria', 'Cambio'), ('caducidad', 'Regla'), ('caducidad', 'Control'), ('caducidad', 'Suspension'), ('consultas', 'Consulta'), ('expedientes', 'Expediente'), ('expedientes', 'Parte'), ('expedientes', 'Movimiento'), ('expedientes', 'Escrito'), ('expedientes', 'VersionEscrito'), ('expedientes', 'Documento'), ('honorarios', 'ValorUnidad'), ('honorarios', 'Honorario'), ('honorarios', 'Pago'), ('modelos', 'Modelo'), ('personas', 'Persona'), ('plazos', 'Plazo')]


def asignar(apps, schema_editor):
    Usuario = apps.get_model("usuarios", "Usuario")
    sin_estudio = [apps.get_model(a, m).objects.filter(estudio__isnull=True) for a, m in MODELOS]
    usuarios = Usuario.objects.filter(estudio__isnull=True)
    # Solo los catálogos iniciales (plazos y reglas) no alcanzan para crear un estudio.
    datos_propios = usuarios.exists() or any(
        qs.exists() for qs, (a, m) in zip(sin_estudio, MODELOS)
        if (a, m) not in {("plazos", "Plazo"), ("caducidad", "Regla")}
    )
    if not datos_propios:
        # Base nueva: los catálogos de las migraciones se cargan en cada estudio al crearlo.
        apps.get_model("plazos", "Plazo").objects.filter(estudio__isnull=True).delete()
        apps.get_model("caducidad", "Regla").objects.filter(estudio__isnull=True).delete()
        return
    estudio = apps.get_model("estudios", "Estudio").objects.create(
        nombre="Estudio 1", tipo="equipo",
    )
    for qs in sin_estudio:
        qs.update(estudio=estudio)
    usuarios.update(estudio=estudio)
    Usuario.objects.filter(estudio=estudio, is_superuser=True).update(rol="admin")


class Migration(migrations.Migration):
    dependencies = [('agenda', '0006_borradopendiente_estudio_conexiongoogle_estudio_and_more'), ('auditoria', '0003_cambio_estudio'), ('caducidad', '0003_remove_regla_regla_unica_control_estudio_and_more'), ('consultas', '0002_consulta_estudio'), ('expedientes', '0012_documento_estudio_escrito_estudio_expediente_estudio_and_more'), ('honorarios', '0002_remove_valorunidad_valor_unico_por_fecha_and_more'), ('modelos', '0002_modelo_estudio'), ('personas', '0003_remove_persona_persona_dni_unico_and_more'), ('plazos', '0003_remove_plazo_plazo_unico_plazo_estudio_and_more'), ('usuarios', '0005_alter_usuario_managers_usuario_estudio_and_more'), ('estudios', '0001_initial')]

    operations = [migrations.RunPython(asignar, migrations.RunPython.noop)]
