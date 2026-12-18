"""Plazos frecuentes leídos en el CPCC y la ley 15057 (ver docs/plazos.md). Sin validar."""

from django.db import migrations

NOTIFICACION = "la notificación"
TRIBUNALES = (
    "Rige donde funcionan los Juzgados del Trabajo (art. 87). Si el órgano sigue siendo un "
    "Tribunal de Trabajo, confirmar el plazo."
)

# (acto, días, norma, desde, notas)
CIVIL = [
    ("Contestar demanda (ordinario)", 15, "CPCC art. 337", "la notificación del traslado",
     "Se amplía por distancia (arts. 340 y 158)."),
    ("Contestar demanda (sumario)", 10, "CPCC art. 484", "la notificación del traslado", ""),
    ("Contestar demanda (sumarísimo)", 5, "CPCC art. 496 inc. 2", "la notificación del traslado", ""),
    ("Contestar reconvención (ordinario)", 15, "CPCC art. 356", NOTIFICACION, ""),
    ("Contestar reconvención (sumario)", 10, "CPCC art. 485", NOTIFICACION, ""),
    ("Excepciones previas (ordinario)", 10, "CPCC art. 344", "la notificación de la demanda",
     "Son los primeros 10 días del plazo para contestar. Con ampliación por distancia hay una "
     "regla especial: leer el último párrafo del art. 344."),
    ("Contestar traslado de documentos", 5, "CPCC art. 356", NOTIFICACION, ""),
    ("Contestar traslado o vista sin plazo propio", 5, "CPCC art. 150", NOTIFICACION, ""),
    ("Alegar un hecho nuevo", 5, "CPCC art. 363", "la providencia de apertura a prueba", ""),
    ("Incidente: contestar el traslado", 5, "CPCC art. 180", NOTIFICACION,
     "Al contestar se ofrece la prueba. En sumario y sumarísimo lo fija el juez (art. 187)."),
    ("Nulidad de actuaciones: promover el incidente", 5, "CPCC art. 170",
     "el conocimiento del acto", "Elegir «Ya sé en qué fecha quedó notificada»."),
    ("Aclaratoria (primera instancia)", 3, "CPCC art. 166 inc. 2", NOTIFICACION, ""),
    ("Aclaratoria (Cámara)", 5, "CPCC art. 267", NOTIFICACION, ""),
    ("Reposición o revocatoria", 3, "CPCC art. 239", NOTIFICACION, "Contra providencias simples."),
    ("Contestar reposición", 3, "CPCC art. 240", NOTIFICACION, ""),
    ("Apelar", 5, "CPCC art. 244", NOTIFICACION, "Salvo que haya un plazo especial."),
    ("Memorial (apelación en relación)", 5, "CPCC art. 246",
     "la notificación de la providencia que concede el recurso", ""),
    ("Contestar memorial", 5, "CPCC art. 246", "la notificación del traslado", ""),
    ("Expresar agravios (ordinario)", 10, "CPCC art. 254", NOTIFICACION, ""),
    ("Expresar agravios (sumario)", 5, "CPCC art. 254", NOTIFICACION, ""),
    ("Contestar agravios (ordinario)", 10, "CPCC art. 260", "la notificación del traslado", ""),
    ("Contestar agravios (sumario)", 5, "CPCC art. 260", "la notificación del traslado", ""),
    ("Alegato (primera instancia, ordinario)", 6, "CPCC art. 480", NOTIFICACION,
     "Se turna entre las partes según el orden de entrega del expediente: controlar desde "
     "cuándo corre el propio."),
    ("Queja ante la Cámara", 5, "CPCC art. 275", "la notificación de la denegatoria",
     "Se amplía por distancia."),
    ("Queja ante la Suprema Corte", 5, "CPCC art. 292", "la notificación de la denegatoria",
     "Se amplía por distancia."),
    ("Inaplicabilidad de ley (SCBA)", 10, "CPCC art. 279", "la notificación de la sentencia",
     "Controlar monto mínimo y depósito previo (arts. 278 y 280)."),
    ("Nulidad extraordinaria (SCBA)", 10, "CPCC arts. 297 y 279", "la notificación de la sentencia",
     "El art. 297 remite al 279 «en lo pertinente»."),
    ("Memorial ante la Suprema Corte", 10, "CPCC art. 284",
     "la notificación de la providencia de autos", ""),
    ("Ejecutivo: oponer excepciones", 5, "CPCC art. 540", "la intimación de pago",
     "Junto con la prueba."),
    ("Ejecutivo: contestar excepciones", 5, "CPCC art. 545", "la notificación del traslado", ""),
    ("Responder intimación por caducidad", 5, "CPCC art. 315", "la notificación de la intimación",
     ""),
    ("Promover la demanda tras una cautelar", 10, "CPCC art. 207", "la traba de la medida",
     "Elegir «Ya sé en qué fecha quedó notificada» y cargar la fecha de la traba."),
]
LABORAL = [
    ("Subsanar defectos de la demanda", 5, "Ley 15057 art. 32", NOTIFICACION, ""),
    ("Contestar demanda", 10, "Ley 15057 art. 33", "la notificación del traslado",
     "Se amplía por distancia (art. 33)."),
    ("Contestar el traslado de la contestación", 5, "Ley 15057 art. 34", "la notificación", ""),
    ("Contestar reconvención", 10, "Ley 15057 art. 34", "la notificación", ""),
    ("Nulidad de procedimiento", 5, "Ley 15057 art. 14", "el conocimiento del acto",
     "Elegir «Ya sé en qué fecha quedó notificada»."),
    ("Impugnar o pedir explicaciones de una pericia", 5, "Ley 15057 art. 44",
     "la notificación del traslado", "Puede fijarse otro plazo por la complejidad."),
    ("Observar la liquidación", 5, "Ley 15057 art. 59", NOTIFICACION, ""),
    ("Aclaratoria", 3, "Ley 15057 art. 68", NOTIFICACION, ""),
    ("Revocatoria", 3, "Ley 15057 art. 70", NOTIFICACION, ""),
    ("Contestar revocatoria", 3, "Ley 15057 art. 70", "la notificación del traslado", ""),
    ("Apelar la sentencia definitiva", 10, "Ley 15057 art. 72", NOTIFICACION,
     "Se interpone y se funda en el mismo plazo."),
    ("Apelar decisiones posteriores a la sentencia", 5, "Ley 15057 art. 72", NOTIFICACION,
     "Se interpone y se funda en el mismo plazo."),
    ("Apelar una cautelar o autosatisfactiva", 5, "Ley 15057 art. 75", NOTIFICACION, ""),
    ("Contestar agravios", 5, "Ley 15057 art. 73", "la notificación del traslado", ""),
    ("Queja por apelación denegada", 5, "Ley 15057 art. 76", "la notificación de la denegatoria",
     ""),
    ("Responder intimación por caducidad", 5, "Ley 15057 art. 11",
     "la notificación de la intimación", ""),
]


def cargar(apps, schema_editor):
    Plazo = apps.get_model("plazos", "Plazo")
    for fuero, lista, comun in (("civil", CIVIL, ""), ("laboral", LABORAL, TRIBUNALES)):
        for nombre, dias, norma, desde, notas in lista:
            Plazo.objects.get_or_create(
                fuero=fuero, nombre=nombre,
                defaults={
                    "dias": dias, "norma": norma, "desde": desde,
                    "notas": " ".join(filter(None, [notas, comun])),
                },
            )


class Migration(migrations.Migration):
    dependencies = [("plazos", "0001_initial")]

    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
