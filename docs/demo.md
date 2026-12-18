# Demo gratuita (datos inventados)

Para que prueben las pantallas desde cualquier lado. **No es el sistema del estudio: nunca cargar datos reales.**

## Publicarla en Render

Antes: el código tiene que estar confirmado en git (commit).

1. **Repositorio privado en GitHub.** Crear uno vacío (sin README) y, desde la carpeta del proyecto:
   ```powershell
   git remote add origin https://github.com/TU-USUARIO/NOMBRE.git
   git push -u origin main
   ```
2. **Cuenta en [render.com](https://render.com)** y darle acceso solo a ese repositorio.
3. En Render: **New → Blueprint** y elegir el repositorio. En **Blueprint Path** poner `render-demo.yaml` (el `render.yaml` es el de la plataforma).
4. Cuando pida `LEX_DEMO_CLAVE`, poner una clave **nueva, de 12 caracteres o más**, que no se use en otro lado. Generarla con un gestor de contraseñas.
5. Revisar que figuren los planes **Free** antes de confirmar. Si pide un medio de pago o muestra un costo, frenar y revisar.
6. Esperar el primer despliegue y abrir la dirección `...onrender.com` que muestra.

## Usuarios

`abogada`, `procurador` y `administrativo`, los tres con la clave de `LEX_DEMO_CLAVE`.

La clave se pide solo al crear el Blueprint. Para cambiarla: en el servicio, **Environment**, editar `LEX_DEMO_CLAVE` y volver a desplegar.

**Usuario `visita` (opcional, para publicar).** Si se carga `LEX_DEMO_VISITA_CLAVE` (12 caracteres o más y distinta de `LEX_DEMO_CLAVE`), al desplegar se crea el usuario `visita`, que ve todo como una abogada. Esa clave es la que se puede poner en un portfolio o mandar a quien quiera mirar; la de los otros usuarios queda privada. Para cortar el acceso, borrar la variable y volver a desplegar: `visita` queda desactivado.

## Qué datos trae

Doce causas de distintos fueros con movimientos, escritos, agenda, controles de caducidad en todos sus estados, honorarios con pagos, cuatro modelos y consultas (una con aviso de conflicto). **Todo es inventado**, incluidos los valores del JUS. La demo no trae archivos adjuntos.

Los datos se cargan solo si la base no tiene causas. Si se publicó antes de esta versión, hay que borrar la base y crearla de nuevo.

## Límites (plan gratuito, según la documentación de Render al 28/11/2026)

- Se apaga tras **15 minutos** sin uso; la primera visita siguiente tarda alrededor de un minuto.
- La base **vence a los 30 días**. Hay 14 días de gracia para pasarla a un plan pago y después se borra.
- Una sola base gratuita por espacio de trabajo y sin backups.
- Render puede reiniciar el servicio en cualquier momento.

## Qué cambia respecto del sistema normal

- Muestra una franja de "DEMO" y pide a los buscadores que no la indexen.
- No se pueden subir archivos (para que no entren documentos reales).
- No hay superusuario.
- No tiene límite de intentos de ingreso: por eso importa que la clave sea larga.

Lo que escriban los demás se ve entre los tres usuarios. Antes de compartir la dirección, avisar que **no peguen escritos reales**; para probar el pegado desde Word, usar un texto inventado con el mismo formato.

## Actualizarla y borrarla

Cada `git push` a `main` vuelve a desplegar; los datos se conservan. Al terminar, borrar el servicio y la base desde Render.
