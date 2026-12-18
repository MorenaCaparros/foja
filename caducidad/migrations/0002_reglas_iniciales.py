from django.db import migrations

PBA = "Provincia de Buenos Aires"
NACION = "Nación"
INFERENCIA = "Plazo no confirmado: es una inferencia. Verificar antes de usar."

# (jurisdicción, nombre, meses, días de intimación, norma, notas). Sin meses: no procede.
REGLAS = [
    (PBA, "Civil y comercial · primera o única instancia", 6, 5, "CPCC art. 310", ""),
    (PBA, "Civil y comercial · segunda o ulterior instancia", 3, 5, "CPCC art. 310", ""),
    (PBA, "Sumario, sumarísimo o juicio ejecutivo", 3, 5, "CPCC art. 310", ""),
    (PBA, "Justicia de paz", 3, 5, "CPCC art. 310",
     "Revisar según la materia que tramite."),
    (PBA, "Incidente", 3, 5, "CPCC", INFERENCIA),
    (PBA, "Laboral · sumarísimo (conocimiento)", 3, 5, "Ley 15057 art. 11",
     "Solo si no hay un deber específico del juez de actuar."),
    (PBA, "Laboral · demás juicios (conocimiento)", 6, 5, "Ley 15057 art. 11",
     "Solo si no hay un deber específico del juez de actuar."),
    (PBA, "Contencioso administrativo", 6, 5, "Ley 12008 art. 62", ""),
    (PBA, "Contencioso · procesos especiales y vías de hecho", 3, 5, "Ley 12008", ""),
    (PBA, "Apremio fiscal", 3, 10, "Ley 13406 art. 18 bis",
     INFERENCIA + " No puede intimarse ni declararse de oficio."),
    (PBA, "Sucesiones y procesos voluntarios", None, None, "CPCC art. 313",
     "Salvo que haya controversia."),
    (PBA, "Ejecución de sentencia", None, None, "CPCC art. 313", ""),
    (NACION, "Primera o única instancia", 6, None, "CPCCN art. 310",
     "El pedido se sustancia con traslado; revisar el art. 315."),
    (NACION, "Segunda o tercera instancia", 3, None, "CPCCN art. 310", ""),
    (NACION, "Sumarísimo, ejecutivo, ejecuciones especiales e incidentes", 3, None,
     "CPCCN art. 310", ""),
    (NACION, "Incidente de caducidad", 1, None, "CPCCN art. 310", ""),
]


def cargar(apps, schema_editor):
    Regla = apps.get_model("caducidad", "Regla")
    for jurisdiccion, nombre, meses, dias, norma, notas in REGLAS:
        Regla.objects.get_or_create(
            jurisdiccion=jurisdiccion, nombre=nombre,
            defaults={
                "procede": meses is not None, "meses": meses, "dias_intimacion": dias,
                "norma": norma, "notas": notas,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('caducidad', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
