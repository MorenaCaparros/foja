# Calculadora de plazos

Hecha el 30/11/2026. **Sin validar:** la tienen que revisar una abogada o abogado y probarse contra casos resueltos antes de confiar en ella. Las fuentes las leyó un asistente de IA.

## Qué hace
Menú **Cálculos → Plazos**, o botón **Calcular plazo** en la ficha (trae el departamento judicial de la causa).

- **Cuándo vence:** se elige un plazo frecuente o se escriben los días, el tipo de notificación y la fecha. Muestra vencimiento, día de gracia, pasos, calendario, detalle día por día y avisos.
- **Contar hacia atrás:** el enésimo día hábil anterior a una fecha (por ejemplo, una audiencia).
- **Días entre dos fechas:** cuántos son hábiles y qué se descontó.
- **Agendar** el resultado en la causa (queda el detalle en las notas), **copiar** e **imprimir**. La dirección de la página guarda el cálculo.
- **Plazos frecuentes:** se agregan, editan, desactivan y validan desde la aplicación. Cambiar los días o la norma quita la validación.

## Reglas programadas

| Tema | Cómo se calcula | Fuente |
|---|---|---|
| Comienzo | Desde el día siguiente a la notificación; no se cuentan inhábiles | CPCC art. 156; ley 15057 art. 17 |
| Días inhábiles | Fines de semana, feriados, ferias y asuetos cargados | CPCC art. 152 |
| Notificación electrónica | Primer martes o viernes **posterior** a quedar disponible, o el siguiente hábil | Preguntas frecuentes de la SCBA sobre el Ac. 4013 (t.o. 4039); ley 15057 art. 16 |
| Electrónica con urgencia | El día en que queda disponible | Ídem |
| Por nota | Primer martes o viernes posterior a la resolución, o el siguiente hábil | CPCC art. 133. Que no valga el mismo día es **interpretación** |
| Cédula o personal | La fecha cargada | — |
| Distancia | Un día cada 200 km, o fracción no menor de 100 | CPCC art. 158; ley 15057 art. 33 |
| Gracia | El día hábil siguiente, primeras cuatro horas | CPCC art. 124 (ley 13708) |

## Criterios
- Ante la duda, **la fecha más temprana**: un día inhábil **a confirmar se cuenta como hábil**, con aviso. Las ferias importadas vienen a confirmar: hay que confirmarlas en **Ferias y feriados**.
- Avisa si no hay feriados o ferias cargados para algún año o mes del período.
- En días corridos se cuentan los inhábiles, no se mueve el vencimiento y no se calcula gracia.

## Qué no hace
- Plazos en horas, meses o años (la caducidad tiene su propia pantalla).
- Suspensiones o interrupciones de un expediente en particular, salvo que se carguen como días inhábiles (valen para todas las causas de esa jurisdicción o departamento).
- Reglas del proceso penal, contencioso administrativo (ley 12008) o fueros federales y nacionales.
- Regla de las cédulas con código QR (cinco días de descarga).
- Descuento especial del art. 344 en excepciones previas con ampliación por distancia (el plazo lo avisa en sus notas).

## Falta verificar
- El texto del acuerdo sobre notificación electrónica: no se pudo leer el PDF oficial, solo las preguntas frecuentes; tampoco se descartó una modificación posterior.
- Qué departamentos judiciales siguen con Tribunales de Trabajo y qué plazos rigen ahí (ley 15057 art. 87).
- Si el plazo de gracia vale para presentaciones electrónicas y en laboral.
- Desde cuándo corre cada plazo frecuente: en varios el código no lo dice y se aplicó la regla general.
- Ferias y feriados 2027.

## Fuentes
- CPCC: https://normas.gba.gob.ar/documentos/VrQlgSOB.html
- Ley 15057: https://normas.gba.gob.ar/documentos/xAzwAFoB.html
- SCBA, preguntas frecuentes: https://www.scba.gov.ar/paginas.asp?id=48742

## Casos para validar
Cada caso resuelto que pase el estudio (fecha disponible, plazo, departamento y vencimiento correcto) se convierte en una prueba automática en `plazos/tests.py`.
