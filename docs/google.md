# Google: ingreso, Calendar y Drive

El mismo cliente de Google sirve para tres cosas: **ingresar con Google** (solo pide nombre y correo, sin la advertencia de app no verificada), **Google Calendar** y **Google Drive** del estudio, para los archivos.


Cada persona conecta **su propia cuenta de Google**. En su Google aparece un calendario llamado **Estudio** con la agenda, y lo que cargue ahí entra a Foja a su cargo. Probado solo con un calendario simulado: **falta probarlo con una cuenta real** (una cuenta de prueba, no la de un estudio).

Cada persona elige:
- **Qué eventos:** solo los que tiene a cargo (por defecto) o todos los del estudio.
- **Con qué datos:** solo tipo, número de causa y fecha (por defecto) o también título y carátula. Las notas nunca se envían.

## 1. Crear las claves (una vez, para toda la plataforma)

En [console.cloud.google.com](https://console.cloud.google.com), con la cuenta de Foja. Los nombres de los menús pueden cambiar.

1. Crear un proyecto, por ejemplo `foja`.
2. **APIs y servicios → Biblioteca:** habilitar **Google Calendar API** y **Google Drive API**.
3. **Pantalla de consentimiento (Google Auth Platform):** público **Externo**, nombre de la app, correo de contacto y, cuando haya, la política de privacidad.
4. **Acceso a los datos:** agregar los permisos:
   - `.../auth/calendar.app.created`: solo los calendarios creados por Foja.
   - `.../auth/drive.file`: solo los archivos y carpetas que crea Foja. No ve el resto del Drive.

   No agregar permisos de Gmail. Mandar correos (`gmail.send`) es un permiso **sensible**: obliga a verificar la app, y eso pide un dominio propio. Se decidió no usarlo por ahora (02/12/2026).
5. **Público:** pasar a **En producción**. En "Prueba" la autorización vence a los 7 días. Sin verificación de Google aparece una advertencia al autorizar; para muchos usuarios hay que pedir la verificación.
6. **Clientes → Crear → Aplicación web.** En **URI de redireccionamiento autorizados** poner las dos:
   - `https://<la-dirección-del-servidor>/google/volver/` (Calendar y Drive)
   - `https://<la-dirección-del-servidor>/ingresar/google/volver/` (Ingresar con Google)

   Copiar el ID y el secreto.

No subir esas claves a GitHub ni pegarlas en el chat: se cargan como variables del servidor (`LEX_GOOGLE_CLIENT_ID` y `LEX_GOOGLE_CLIENT_SECRET`).

## 2. Conectar

Cada persona: **Agenda → Google Calendar → Conectar mi Google**, autoriza y toca **Sincronizar ahora**.

Después se sincroniza sola una vez por hora, de 7 a 22, con la misma tarea programada que manda los avisos al celular (`.github/workflows/avisos.yml`). A mano: `manage.py sincronizar_google`.

## 3. Google Drive del estudio

Un admin, una sola vez: **Administrar → Google Drive → Conectar Google Drive**. Conviene una cuenta de Google **del estudio**, no la personal de alguien.

- **Orden de las carpetas:** `Foja – <estudio>/Causas/<N° – carátula>/` y `Foja – <estudio>/Clientes/<Apellido, Nombre>/`.
- **Sin Drive conectado:** en la web no se pueden subir archivos. El disco del servidor de Render se borra en cada publicación.
- **Espacio:** se revisa una vez por día con la tarea programada. Los admins ven un aviso al 80, 90 y 95 %, y antes de cada subida se revisa que el archivo entre.
- **Borrar:** un archivo borrado en Foja va a la papelera del Drive, donde queda 30 días.
- **Si se borra la carpeta desde Drive:** se arma de nuevo con la próxima subida. Los archivos que estaban ahí figuran como "no disponible".
- **Cambiar de cuenta:** los archivos de la cuenta anterior quedan en esa cuenta y Foja ya no los abre.
- **Escritos:** se guardan en Foja, no en el Drive.
- **Si quien lo conectó deja el estudio:** se desconecta y se avisa a los admins. Lo mismo con el Calendar de cada persona: deja de sincronizarse.

## Cómo se comporta

| Situación | Resultado |
|---|---|
| Se agenda en el sistema | Aparece en el Google de cada persona que lo copia |
| Se crea en el Google de una persona | Entra como tarea sin causa, a cargo de esa persona |
| Se mueve en Google una tarea o audiencia | Se aplica (y llega a los otros Google) |
| Se mueve en Google un **vencimiento** | Queda para que esa persona lo confirme |
| Cambió en los dos lados | Queda para confirmar |
| Se borra en Google | No se borra acá: queda para confirmar |
| Se borra en el sistema | Se borra en todos los Google |
| Pasa a estar a cargo de otra persona | Sale del Google de quien solo copia lo suyo |
| Eventos repetidos, o de hace más de 30 días | No se importan |

Lo pendiente de confirmar le aparece a cada persona en su pantalla de inicio. "Cumplido" se muestra con ✓ en Google; marcarlo allá no lo marca en el sistema.

El token se guarda cifrado con `LEX_SECRET_KEY`: si se cambia esa clave, cada persona tiene que volver a conectar.

## Versión instalada en una PC (sin mantenimiento)

Con el instalador, el cliente es de tipo **Aplicación de escritorio**, se conecta solo desde la PC servidor (`http://127.0.0.1`) y la sincronización automática se programa con `scripts\programar-sincronizacion.ps1`.

Hasta el 01/12/2026 había una sola conexión por estudio. Al migrar, esa conexión queda como la de quien la había conectado, copiando "todo lo del estudio", así que sigue funcionando igual.
