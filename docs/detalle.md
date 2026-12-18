# Foja: detalle técnico

Referencia completa de funciones, variables y comandos. El resumen está en el [README](../README.md).

## Instalar en el estudio
Un `.exe` que se ejecuta en la computadora que guarda los datos; las demás entran por el navegador. No necesita internet ni instalar nada aparte. Pasos, backups, actualización y cómo armarlo: [docs/instalacion.md](instalacion.md). Usa SQLite en modo WAL (se puede pasar a PostgreSQL con las variables `LEX_DB_*` en `ajustes.env`). HTTPS dentro de la oficina: opcional, se activa en **Esta PC**.

## Escritos: historial y Word
- **Historial:** mientras se escribe se aparta una copia la primera vez, cuando cambia la persona, tras 10 minutos y antes de borrar mucho texto de una vez; también antes de recuperar una versión o de reemplazar el texto. No son todas las teclas: es una copia cada tanto.
- **Descargar Word:** `.docx` en A4. Márgenes y letra a confirmar con el estudio.
- **Traer Word:** crea un escrito nuevo desde un `.docx` (en el historial se puede reemplazar uno existente). Se conservan títulos, negrita, cursiva, subrayado, alineación, sangría, listas, citas y enlaces. **No se traen** imágenes, notas al pie, encabezados ni la grilla de las tablas (se avisa), ni tipografías y colores. Conviene guardar el original. En la demo está desactivado.

## Pegar actuaciones de la MEV
En la ficha, **Pegar de la MEV**: se pega el texto copiado y se completan la fecha de la actuación, un título propio y palabras clave. El sistema no entra a la MEV.

## Desarrollo (PowerShell)

```powershell
py -3.12 -m venv .venv                 # solo la primera vez
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:LEX_DEBUG = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Abrir http://127.0.0.1:8000/. Tests: `.\.venv\Scripts\python.exe manage.py test`.

**Datos de ejemplo** (todo inventado), solo sobre una base sin causas ni personas:

```powershell
.\.venv\Scripts\python.exe manage.py datos_demo --local
```

Crea los usuarios `abogada`, `procurador` y `administrativo`; la clave queda en `acceso-local.txt` (git lo ignora).

Para publicar una demo gratuita con datos inventados: [docs/demo.md](demo.md).

## Variables de entorno

| Variable | Uso |
|---|---|
| `LEX_DEBUG` | `1` solo en desarrollo |
| `LEX_DIAS_AVISO` | Días de anticipación en la pantalla de inicio (7) |
| `LEX_DIAS_DORMIDA` | Días sin movimientos para señalar una causa (60) |
| `LEX_DIAS_AVISO_CADUCIDAD` | Con cuántos días avisa una caducidad (30) |
| `LEX_GOOGLE_CLIENT_ID`, `LEX_GOOGLE_CLIENT_SECRET` | Google Calendar |
| `LEX_SECRET_KEY` | Obligatoria sin `LEX_DEBUG` |
| `LEX_ALLOWED_HOSTS` | Nombres o IP del servidor, separados por coma |
| `LEX_DB_NAME`, `LEX_DB_USER`, `LEX_DB_PASSWORD`, `LEX_DB_HOST`, `LEX_DB_PORT` | PostgreSQL. Sin `LEX_DB_NAME` se usa SQLite |

`LEX_MEDIA_DIR` cambia la carpeta de adjuntos (por defecto `media`). Las de backups están en [docs/backups.md](backups.md).

## Roles

Se eligen en cada usuario. Los permisos de cada rol están en [usuarios/permisos.py](../usuarios/permisos.py) y hay que confirmarlos con el estudio.

| | Abogado/a | Procurador/a | Administrativo/a |
|---|---|---|---|
| Personas | ver, cargar, editar | ver, cargar, editar | ver, cargar, editar |
| Expedientes | ver, cargar, editar | ver, editar | ver, cargar, editar |
| Partes | todo | ver | ver, cargar, editar |
| Movimientos | todo | ver, cargar, editar | ver |
| Documentos | todo | ver, cargar | ver, cargar |
| Escritos | todo | ver, cargar, editar | ver |
| Eventos de agenda | todo | ver, cargar, editar | ver, cargar, editar |
| Días inhábiles | todo | ver | ver |
| Controles de caducidad | todo | ver, cargar, editar | ver |
| Reglas de caducidad | todo | ver | ver |
| Plazos frecuentes | todo | ver | ver |
| Modelos | todo | ver, cargar, editar | ver |
| Consultas | todo | ver, cargar, editar | ver, cargar, editar |
| Honorarios | todo | **no ve** | ver |
| Pagos | todo | **no ve** | ver, cargar |
| Valor de las unidades | todo | **no ve** | ver |

Solo un superusuario administra usuarios o borra personas y expedientes. Todos los roles ven todos los expedientes.

## Estado

Listo: pantalla de inicio con avisos, calendario, pantallas de causas y personas, búsqueda mientras se escribe, ficha con la historia de la causa y escritos con guardado automático, impresión y papelera. Además: usuarios con roles y backups. El panel de Django (`/admin/`) queda para usuarios y días inhábiles.

| Atajo | Qué hace |
|---|---|
| `/` | Ir al buscador |
| `Ctrl + K` | Buscar en todo: causas, personas, escritos, archivos, movimientos y agenda |
| Flechas y `Enter` | Recorrer resultados y abrir |
| `Esc` | Cerrar el recuadro (avisa si hay cambios) |
| Arrastrar archivos a la ficha | Prepararlos para subir |
| `Ctrl + S` en un escrito | Guardar ya |

La búsqueda lee el texto de escritos, PDF, `.docx`, `.odt`, `.txt` y `.csv`. No lee imágenes ni escaneos, ni `.doc` antiguos. Los movimientos se buscan por título, palabras clave y texto, sin importar los acentos; la agenda los respeta. Para releer adjuntos: `manage.py indexar_documentos --todos`.

En los escritos no hay imágenes, tablas, tipografías ni colores.

Google Calendar: [docs/google.md](google.md). Feriados: `manage.py importar_feriados 2026` (con `--provisorio` mientras no esté publicado el oficial). Caducidad (MVP, reglas sin validar): [docs/caducidad.md](caducidad.md). Feriados y ferias también se manejan desde la aplicación.

Modelos: texto con datos como `{{caratula}}` o `{{cliente}}`, que se eligen de una lista en el editor. Honorarios: cargar primero el valor del JUS en **Honorarios → Valor del JUS**; no hay facturación. Consultas: avisan posibles conflictos comparando nombres; **Ver números** muestra cuántas pasan a causa según cómo llegaron y, a quien ve honorarios, cuánto se cobró de esas causas.

**Registro de cambios** (menú *Administrar → Cambios*, solo superusuarios): quién cargó, modificó o borró cada cosa, con el antes y el después; lo borrado queda copiado. Después de 5 claves equivocadas desde una PC hay que esperar 15 minutos (`manage.py desbloquear` lo quita).

**Exportar todo** (en *Esta PC*, o `manage.py exportar <carpeta>`): un ZIP sin cifrar con planillas, escritos en Word y archivos, para no depender del sistema. Todavía no hay importación.

**Calculadora de plazos** (menú *Cálculos → Plazos*, MVP sin validar): vencimiento según el tipo de notificación, ferias, feriados, asuetos del departamento y distancia; día de gracia; calendario; agendar el resultado. Ver [docs/plazos.md](plazos.md).

**Liquidación laboral** (menú *Cálculos → Liquidación*, MVP sin validar): indemnizaciones y liquidación final con cada fórmula a la vista, antes y después de la ley 27.802; se guarda en la causa como escrito. Sin intereses. Ver [docs/liquidacion.md](liquidacion.md).

**Verificación en dos pasos** (tocar el nombre de usuario): código del teléfono, opcional para cada persona. Ver [docs/instalacion.md](instalacion.md#verificación-en-dos-pasos).

**Listados** (en *Causas* o *Agenda*, **Imprimir**): causas agrupadas por juzgado o responsable y agenda de un período, para imprimir o abrir con Excel.

**Herramientas PDF** (en la ficha): unir archivos de la causa o sacar algunas páginas, sin tocar los originales. No lee escaneos.

**HTTPS en la oficina** (en *Esta PC*): certificado propio que se instala una vez en cada computadora. Ver [docs/instalacion.md](instalacion.md#conexión-cifrada-https). En una copia de desarrollo los estilos se sirven solo con `LEX_DEBUG=1`. No cargar datos reales sin haber probado antes la instalación y la recuperación de un backup en la PC definitiva.
