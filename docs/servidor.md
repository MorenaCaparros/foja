# Poner Foja en internet (gratis)

Todo con la cuenta de Foja y sin tarjeta.

| Parte | Servicio | Límite gratis |
|---|---|---|
| La app | Render (plan free) | Se duerme sin uso y la primera entrada tarda alrededor de un minuto |
| La base | Supabase (free) | 500 MB; se pausa tras 7 días sin actividad (la tarea también lo evita) |
| Avisos y Google cada 10 min | GitHub Actions | Gratis en repositorios públicos; 2000 min/mes en privados |
| Correo | Gmail de Foja | **Falta programar el envío** (Render gratis bloquea el correo común) |
| Archivos | Drive de cada estudio | **Falta (fase 4).** Hasta entonces, lo que se sube se pierde al reiniciar: no subir archivos reales |

Las claves **no se pegan en el chat ni se suben a GitHub**: se cargan en Render y en GitHub, en los lugares que se indican.

## 1. Supabase (la base)

1. Entrar a [supabase.com](https://supabase.com) con la cuenta de Foja → **New project**.
2. Nombre `foja`. Elegir una **clave de la base** larga y guardarla en un lugar seguro (no en el chat).
3. Región: **América**. El proyecto de Foja quedó en **us-east-2 (Ohio)**; el servidor de Render se pone en Ohio también (ya está así en `render.yaml`).
4. Cuando termine de crear: botón **Connect** → pestaña de conexión → **Session pooler**. Copiar la dirección `postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-...pooler.supabase.com:5432/postgres`.
5. Reemplazar `[YOUR-PASSWORD]` por la clave del paso 2. Si la clave tiene símbolos como `@`, `#` o `/`, conviene elegir otra sin símbolos raros, solo letras y números largos.
6. En **Project Settings → Data API** se puede desactivar la Data API: Foja no la usa y así la base solo se alcanza con la clave.

Esa dirección completa es el `DATABASE_URL` del paso 3.

## 2. Claves de los avisos al celular

En la PC, una sola vez:

```
$env:LEX_DEBUG="1"; .venv\Scripts\python manage.py claves_avisos
```

Muestra `LEX_VAPID_PUBLICA` y `LEX_VAPID_PRIVADA`. Se cargan en Render (paso 3). Si se cambian, cada persona tiene que volver a activar los avisos.

## 3. Render (la app)

1. Entrar a [render.com](https://render.com) con **GitHub** (la cuenta del repositorio).
2. **New → Blueprint** → elegir el repositorio. Toma `render.yaml` (el de la plataforma).
3. Pide los valores que no están en el archivo:
   - `DATABASE_URL`: la del paso 1.
   - `LEX_VAPID_PUBLICA` y `LEX_VAPID_PRIVADA`: las del paso 2.
   - `LEX_VAPID_CONTACTO`: `mailto:` seguido del correo de Foja.
   - `LEX_EMAIL_FROM`: `Foja <correo de Foja>`.
   - `LEX_GOOGLE_CLIENT_ID` y `LEX_GOOGLE_CLIENT_SECRET`: dejar vacíos hasta el paso 5.
4. **Apply.** La primera vez tarda unos minutos: instala, crea las tablas en Supabase y arranca. La dirección queda como `https://foja-xxxx.onrender.com`.
5. Abrirla: tiene que aparecer la pantalla de ingreso.

`LEX_SECRET_KEY` y `LEX_TAREAS_CLAVE` las inventa Render. **No cambiar `LEX_SECRET_KEY`**: cifra las conexiones de Google y las sesiones.

### Cuenta de soporte (vos)

Para entrar al panel y resolver pedidos de baja de admins. En la PC, con la dirección de Supabase solo en esa ventana:

```
$env:LEX_WEB="1"; $env:LEX_SECRET_KEY="x"; $env:DATABASE_URL="<la del paso 1>"
.venv\Scripts\python manage.py createsuperuser
```

Después cerrar esa ventana. El panel queda en `/admin/` y pide la verificación en dos pasos.

## 4. GitHub (avisos y Google una vez por hora)

En el repositorio: **Settings → Secrets and variables → Actions → New repository secret**:

- `FOJA_URL`: la dirección de Render, sin barra al final.
- `FOJA_TAREAS_CLAVE`: en Render, servicio `foja` → **Environment** → copiar `LEX_TAREAS_CLAVE`.

En **Actions** aparece "Avisos" corriendo una vez por hora, de 7 a 22. GitHub puede demorarla unos minutos en horas de mucho uso. Si el repositorio pasa 60 días sin cambios, GitHub la pausa: se reactiva desde Actions.

## 5. Google Cloud (Calendar y, más adelante, el correo)

Seguir [google.md](google.md), sección 1, con la cuenta de Foja. Las direcciones de vuelta son `https://foja-xxxx.onrender.com/google/volver/` (Calendar) y `https://foja-xxxx.onrender.com/ingresar/google/volver/` (ingresar con Google). Después cargar el ID y el secreto en Render (**Environment**) y guardar: se vuelve a desplegar solo.

## Correo

Render gratis bloquea los puertos de correo, así que el envío por Gmail tiene que ir por la API de Gmail (falta programarlo). Mientras tanto, los correos (confirmar registro, invitaciones) **no salen**: quedan en **Logs** del servicio en Render, y desde ahí se puede copiar el enlace para probar.

## Antes de sumar estudios de verdad

Ver la fase 5 en [plataforma-web.md](plataforma-web.md): copias de la base fuera de Supabase (el plan gratis no las guarda), política de privacidad y archivos en Drive.
