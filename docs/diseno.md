# Sistema de diseño de Foja

Estética **B+C**, elegida junto con el estudio en diciembre de 2026:
- de la **B**, el tablero en bloques: fondo lila grisáceo, tarjetas blancas muy redondeadas y sin borde, barra lateral oscura con íconos y bloques pastel con números;
- de la **C**, los vencimientos: la tira de dos semanas con puntos y la lista densa con horario en letra de máquina.

Las variables están en `static/tokens.css` y los componentes en `static/estilos.css`. El panel de configuración usa las mismas variables (`static/admin-foja.css`). **Regla:** los componentes usan solo variables (`var(--…)`). Ningún color, tamaño de letra, radio ni sombra se escribe fijo fuera de `tokens.css`. Para cambiar el aspecto, se cambian las variables.

## Variables

### Color: paleta base
`--bordo-*`, `--tinta-*`, `--gris-*`, `--lila-50`, `--rosa-100`, `--menta-100`, etc. **No se usan directo en componentes**: solo para armar los roles.

### Color: roles (los que usan los componentes)
| Variable | Para qué |
|---|---|
| `--fondo` | Detrás de todo |
| `--papel` | Tarjetas, listas, diálogos, menús |
| `--hundido` | Dentro de una tarjeta: días de la tira, fila con el mouse encima |
| `--texto` / `--suave` | Texto principal / secundario (contraste AA) |
| `--borde`, `--campo`, `--borde-campo` | Líneas y campos de formulario |
| `--principal`, `--sobre-principal`, `--principal-suave`, `--acento` | Bordó de la marca, el texto encima, fondos suaves y el anillo de foco |
| `--marca-desde`, `--marca-hasta`, `--marca-brillo`, `--sobre-marca*`, `--regla-marca` | Panel de marca del ingreso |
| `--riel-*` | Barra lateral (oscura en los dos modos) |
| `--bloque-rosa`, `--bloque-lila`, `--bloque-menta`, `--bloque-ambar` | Bloques del tablero |
| `--peligro*`, `--ok*`, `--alerta*`, `--pendiente*`, `--neutro-fondo`, `--inhabil-fondo` | Estados |
| `--ev-vencimiento`, `--ev-audiencia`, `--ev-tarea` | Punto de cada tipo de evento |

El modo oscuro (`:root[data-tema="oscuro"]`) solo redefine roles: los componentes no cambian.

### Tipografía
- **Fuentes:** `--fuente` (Inter si está instalada, si no la del sistema), `--fuente-mono` (horas y fechas de listas) y `--fuente-titular` (serif, solo en el panel de marca). No se descargan fuentes de internet.
- **Tamaños:** `--t-2xs` (11 px), `--t-xs` (12), `--t-sm` (13), `--t-md` (15, el texto normal), `--t-base` (16), `--t-lg` (18), `--t-xl` (22), `--t-2xl` (26, títulos y cifras), `--t-3xl` (36).
- **Pesos:** `--peso-normal`, `--peso-medio`, `--peso-fuerte`, `--peso-negrita`.
- **Escritos:** `--fuente-escrito`, `--t-escrito` (12 pt), `--sangria-escrito` (1,25 cm), `--interlineado-escrito` (1,5), `--interlineado-simple` y `--interlineado-doble`. La hoja del editor imita el Word que se descarga.

### Espacio, radios, sombras y movimiento
- **Espacios**, escala de 4 px: `--e-1` (4 px), `--e-2` (8), `--e-3` (12), `--e-4` (16), `--e-5` (20), `--e-6` (24), `--e-8` (32), `--e-10` (40), `--e-12` (48).
- **Radios:**
  - `--r-xs` y `--r-sm`: etiquetas y botones chicos.
  - `--r-md`: botones, campos y filas.
  - `--r-lg`: tarjetas, paneles y bloques.
  - `--r-pildora`: etiquetas redondas y avatar.
- **Sombras:**
  - `--sombra-1`: tarjetas apoyadas.
  - `--sombra-2`: menús y lo que se levanta al pasar el mouse.
  - `--sombra-3`: diálogos, la tarjeta del ingreso y la barra de abajo del celular.
  - `--velo`: el fondo detrás de un diálogo.
- **Movimiento:** `--dur-rapida`, `--dur-media`, `--curva`.

## Estructura

- **Con sesión iniciada:** `.app` es una grilla con la barra lateral (`.riel`) y el área de contenido (`.area`).
  - Arriba va `.cima`: estudio, buscador, Ctrl K, tema y menú de cuenta con avatar.
  - Debajo va `main`.
- **En el celular (hasta 48rem):**
  - La barra lateral pasa a ser una barra flotante abajo: Inicio, Causas, Agenda, Buscar y Más.
  - Lo marcado `.solo-ancho` se oculta y aparece lo `.solo-celu`.
- **Sin sesión:** las pantallas de ingreso, registro y cuenta con Google extienden `_ingreso.html`, que pone el panel de marca a la izquierda y el formulario a la derecha.
- **Sección actual:** la marca `{% actual 'nombre_de_url' %}`, que pone `aria-current="page"`.

## Componentes

| Componente | Clases | Variantes y notas |
|---|---|---|
| Botón | `.boton` | `.suave`, `.peligro`, `.chico`, `.mini`, `.ancho` (ocupa todo el ancho), `.icono` |
| Botón de Google | `.boton-google` + `_boton_google.html` | Solo aparece si hay cliente de Google configurado |
| Tarjeta | `.tarjeta`, `.angosta` | Sin borde, radio grande y sombra 1 |
| Panel del tablero | `.panel` con `<header><h2>` | El título va en mayúsculas chicas; `h2.alerta` lo pone en rojo |
| Bloque con número | `.bloque` + `.cifra` | Colores: `.rosa`, `.lila`, `.menta`, `.ambar`. Si es un enlace, se levanta al pasar el mouse |
| Tira de días | `.tira` > `a` | `.hoy` va oscuro y `.inhabil` semitransparente. Los puntos son `.punto.vencimiento`, `.punto.audiencia` y `.punto.tarea`. En el celular muestra 7 días |
| Lista de vencimientos | `.vencimientos` > `.venc` (`agenda/_venc.html`) | `.vencido` lleva fondo rojizo. `.marca-hoy` es la etiqueta "Hoy" |
| Líneas cortas | `.lineas` | Texto a la izquierda y dato en monoespaciada a la derecha |
| Pestañas | `.pestanas` | Control segmentado; la elegida lleva `aria-current` |
| Filas, historia, cambios | `.filas`, `.historia`, `.cambios` | Listas de causas, movimientos y auditoría |
| Etiqueta | `.etiqueta` | `.archivado`, `.paralizado`, `.expuesta`, `.pronto`, etc. |
| Aviso | `.aviso` | `.success`, `.error`, `.alerta` |
| Menú | `details.menu` > `summary` + `.opciones` | `.a-la-derecha`. Se cierra al tocar afuera o con Esc (`app.js`) |
| Avatar | `.avatar` | Iniciales sobre bordó |

**Accesibilidad:**
- El foco siempre es visible: anillo bordó, o `--acento` en los campos.
- Los íconos son decorativos (`aria-hidden`) y van con texto al lado, o con `aria-label` en los botones de solo ícono.
- En la barra, la sección actual se anuncia con `aria-current`.

## Al sumar algo nuevo

1. Primero buscar si ya hay un componente que sirva.
2. Si hace falta un valor nuevo, agregarlo como variable en `:root` y en el modo oscuro, y anotarlo acá.
3. Revisarlo en claro, en oscuro y en el celular.
