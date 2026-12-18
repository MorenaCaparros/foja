"""Configuración del proyecto. Los valores sensibles salen de variables de entorno."""

import mimetypes
import os
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

from config import instalacion

# Windows no siempre conoce este tipo; el celular lo necesita para instalar la app.
mimetypes.add_type("application/manifest+json", ".webmanifest")

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# En una PC instalada los datos van aparte del programa (ver docs/instalacion.md).
# Tiene que ir antes de leer cualquier variable LEX_*.
LEX_DATOS = instalacion.activar(BASE_DIR)
LEX_INSTALADO = LEX_DATOS is not None

DEBUG = os.environ.get("LEX_DEBUG") == "1"

SECRET_KEY = os.environ.get("LEX_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Definí LEX_SECRET_KEY (o LEX_DEBUG=1 para desarrollo).")
    SECRET_KEY = "solo-para-desarrollo-local"

ALLOWED_HOSTS = [h for h in os.environ.get("LEX_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
if LEX_INSTALADO:
    ALLOWED_HOSTS = sorted({*ALLOWED_HOSTS, *instalacion.anfitriones()})
LEX_PUERTO = int(os.environ.get("LEX_PUERTO") or instalacion.PUERTO)
LEX_RED = os.environ.get("LEX_RED") == "1"  # ¿entran otras PCs de la oficina?
# Conexión cifrada: el puerto de siempre pasa a ser HTTPS y queda otro, sin cifrar,
# que solo atiende a esta misma PC.
LEX_HTTPS = os.environ.get("LEX_HTTPS") == "1"
LEX_PUERTO_LOCAL = int(os.environ.get("LEX_PUERTO_LOCAL") or LEX_PUERTO - 1)


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'estudios',
    'usuarios',
    'personas',
    'expedientes',
    'agenda',
    'notificaciones',
    'caducidad',
    'plazos',
    'liquidaciones',
    'modelos',
    'honorarios',
    'consultas',
    'respaldos',
    'instalacion',
    'auditoria',
    'drive',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'comun.seguridad.Cabeceras',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'estudios.middleware.EstudioActual',
    'auditoria.registro.Middleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'estudios.middleware.DobleFactorAdmins',  # después de los mensajes: avisa por qué
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            # {% icono "causas" %} en todas las plantillas, sin {% load %}.
            'builtins': ['comun.templatetags.iconos'],
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'comun.contexto.demo',
                'instalacion.contexto.instalacion',
                'drive.contexto.drive',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

# SQLite sirve para desarrollar. En el estudio se usa PostgreSQL (con LEX_DB_NAME definido).
if os.environ.get("LEX_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["LEX_DB_NAME"],
            "USER": os.environ.get("LEX_DB_USER", "postgres"),
            "PASSWORD": os.environ.get("LEX_DB_PASSWORD", ""),
            "HOST": os.environ.get("LEX_DB_HOST", "localhost"),
            "PORT": os.environ.get("LEX_DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
    if LEX_INSTALADO:
        DATABASES["default"].update(
            NAME=LEX_DATOS / "base.sqlite3",
            # Para varias personas a la vez: leer no frena al que escribe, y las
            # escrituras esperan su turno en lugar de fallar.
            OPTIONS={
                "transaction_mode": "IMMEDIATE",
                "timeout": 20,
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;",
            },
        )

AUTH_USER_MODEL = "usuarios.Usuario"
AUTHENTICATION_BACKENDS = ["usuarios.backends.RolBackend"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inicio"
# Pantalla de inicio: con cuántos días de anticipación avisa la agenda y a partir de
# cuántos días sin movimientos se señala una causa. A confirmar con el estudio.
LEX_DIAS_AVISO = int(os.environ.get("LEX_DIAS_AVISO") or 7)
LEX_DIAS_DORMIDA = int(os.environ.get("LEX_DIAS_DORMIDA") or 60)
LEX_DIAS_AVISO_CADUCIDAD = int(os.environ.get("LEX_DIAS_AVISO_CADUCIDAD") or 30)
LOGOUT_REDIRECT_URL = "login"

# Plataforma web: cualquiera puede registrar un estudio (con verificación de correo).
LEX_REGISTRO_ABIERTO = os.environ.get("LEX_REGISTRO_ABIERTO", "1") == "1"
# Quien administra un estudio tiene que usar la verificación en dos pasos.
LEX_DOBLE_FACTOR_ADMINS = os.environ.get("LEX_DOBLE_FACTOR_ADMINS", "1") == "1"

# Correo: invitaciones, verificación y avisos. Sin servidor configurado, se muestran en
# la consola (sirve para desarrollar, no para usar).
if os.environ.get("LEX_EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["LEX_EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("LEX_EMAIL_PORT") or 587)
    EMAIL_HOST_USER = os.environ.get("LEX_EMAIL_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("LEX_EMAIL_PASSWORD", "")
    EMAIL_USE_TLS = os.environ.get("LEX_EMAIL_TLS", "1") == "1"
    EMAIL_TIMEOUT = 15
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("LEX_EMAIL_FROM", "Foja <no-responder@localhost>")

# Avisos al celular (Web Push). Las claves se generan una vez con
# `manage.py claves_avisos` y se cargan en el servidor; nunca van a GitHub.
LEX_VAPID_PUBLICA = os.environ.get("LEX_VAPID_PUBLICA", "")
LEX_VAPID_PRIVADA = os.environ.get("LEX_VAPID_PRIVADA", "")
LEX_VAPID_CONTACTO = os.environ.get("LEX_VAPID_CONTACTO", "mailto:soporte@example.com")
# Clave que usa la tarea programada (GitHub Actions) para pedir que se manden los avisos.
LEX_TAREAS_CLAVE = os.environ.get("LEX_TAREAS_CLAVE", "")
# A dónde avisar una falla de seguridad (/.well-known/security.txt). Sin dato, el del correo
# de los avisos al celular, si es real.
LEX_CONTACTO_SEGURIDAD = os.environ.get("LEX_CONTACTO_SEGURIDAD") or (
    LEX_VAPID_CONTACTO if "example.com" not in LEX_VAPID_CONTACTO else ""
)
STATICFILES_DIRS = [BASE_DIR / "static"]

# Adjuntos. No se publican por URL: se bajan por una vista que controla permisos.
MEDIA_ROOT = Path(os.environ.get("LEX_MEDIA_DIR") or (LEX_DATOS or BASE_DIR) / "media")
MEDIA_URL = "/media/"
LEX_MAX_ADJUNTO_MB = 50

# Google Calendar (ver docs/google.md). Sin estas variables la función queda apagada.
LEX_GOOGLE_CLIENT_ID = os.environ.get("LEX_GOOGLE_CLIENT_ID", "")
LEX_GOOGLE_CLIENT_SECRET = os.environ.get("LEX_GOOGLE_CLIENT_SECRET", "")
# Al agendar, editar o borrar, se manda a Google enseguida (además de la tarea de cada 10 min).
LEX_GOOGLE_AL_MOMENTO = os.environ.get("LEX_GOOGLE_AL_MOMENTO", "1") == "1"

# Backups
LEX_BACKUP_DIR = Path(os.environ.get("LEX_BACKUP_DIR") or (LEX_DATOS or BASE_DIR) / "backups")
LEX_BACKUP_COPIA = os.environ.get("LEX_BACKUP_COPIA", "")  # segundo destino (disco externo, nube)
LEX_BACKUP_CLAVE = os.environ.get("LEX_BACKUP_CLAVE", "")  # cifra los backups
LEX_PG_BIN = os.environ.get("LEX_PG_BIN", "")  # carpeta de pg_dump y pg_restore


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        # OWASP ASVS 5.0 (6.2.1) pide 8 como piso y recomienda más; los datos son de
        # clientes con secreto profesional y no todos usan los dos pasos.
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 12},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'es-ar'

TIME_ZONE = 'America/Argentina/Buenos_Aires'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Instalado: sirve él mismo los estilos y scripts, sin otro servidor web.
if LEX_INSTALADO:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STATIC_ROOT = LEX_DATOS / "estaticos"
    MIDDLEWARE.insert(0, "instalacion.seguridad.CookiesCifradas")


# Demo pública con datos inventados (ver docs/demo.md). No usar para el estudio.
LEX_DEMO = os.environ.get("LEX_DEMO") == "1"
LEX_DEMO_CLAVE = os.environ.get("LEX_DEMO_CLAVE", "")
# Clave del usuario "visita", pensada para publicarse (portfolio). Vacía: no se crea.
LEX_DEMO_VISITA_CLAVE = os.environ.get("LEX_DEMO_VISITA_CLAVE", "")
# La plataforma en internet, con varios estudios (ver docs/servidor.md).
LEX_WEB = os.environ.get("LEX_WEB") == "1"
# En la web el disco del servidor se borra en cada publicación: los adjuntos van a Drive.
LEX_ARCHIVOS_EN_DRIVE = LEX_WEB
# Cuántos intermediarios agregan la dirección de quien entra (Render: uno).
LEX_SALTOS_PROXY = int(os.environ.get("LEX_SALTOS_PROXY") or 1)

if LEX_DEMO and LEX_WEB:
    raise ImproperlyConfigured("La demo y la plataforma van en servidores distintos.")

if LEX_DEMO or LEX_WEB:
    if LEX_INSTALADO:
        raise ImproperlyConfigured("El servidor en internet no se combina con una instalación.")
    if DEBUG:
        raise ImproperlyConfigured("Está en internet: no se puede usar con LEX_DEBUG=1.")
    if os.environ.get("DATABASE_URL"):
        # Si la dirección está mal armada, el error no la repite: lleva la clave.
        try:
            base = urlsplit(os.environ["DATABASE_URL"])
            puerto = base.port
        except ValueError:
            raise ImproperlyConfigured(
                "DATABASE_URL está mal armada. Si la clave tiene símbolos (/ # ? @ [ ]), "
                "cambiala por una de solo letras y números."
            ) from None
        opciones = dict(parse_qsl(base.query))
        if LEX_WEB:
            opciones.setdefault("sslmode", "require")  # la base está en otro proveedor
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": base.path.lstrip("/"),
                "USER": unquote(base.username or ""),
                "PASSWORD": unquote(base.password or ""),
                "HOST": base.hostname or "",
                "PORT": str(puerto or 5432),
                "OPTIONS": opciones,
                # Reusar la conexión ahorra el saludo cifrado en cada pedido.
                "CONN_MAX_AGE": 60 if LEX_WEB else 0,
                "CONN_HEALTH_CHECKS": True,
            }
        }
    anfitrion = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    if anfitrion:
        ALLOWED_HOSTS.append(anfitrion)
        CSRF_TRUSTED_ORIGINS = [f"https://{anfitrion}"]
    # El servidor de Render recibe HTTPS y avisa con esta cabecera.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 365 * 24 * 3600
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # La lista de precarga de los navegadores no acepta subdominios de onrender.com: se
    # suma cuando haya dominio propio (ver docs/seguridad.md).
    SILENCED_SYSTEM_CHECKS = ["security.W021"]
    SECURE_SSL_REDIRECT = True
    # Los errores quedan en los registros de Render (sin datos de los pedidos).
    LOGGING = {
        "version": 1, "disable_existing_loggers": False,
        "handlers": {"consola": {"class": "logging.StreamHandler"}},
        "root": {"handlers": ["consola"], "level": "WARNING"},
        # Ingresos y frenos: quién (número de cuenta) y desde qué dirección, sin claves.
        "loggers": {"foja.seguridad": {"level": "INFO"}},
    }
    # La sesión se corta tras 12 horas sin usar Foja (no dos semanas).
    SESSION_COOKIE_AGE = 12 * 3600
    SESSION_SAVE_EVERY_REQUEST = True
    # Sirve los estilos y scripts sin un servidor web aparte.
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STATIC_ROOT = BASE_DIR / "staticfiles"
    # Cada versión de estilos y scripts tiene otro nombre: el navegador no se queda con la vieja.
    STORAGES = {
        # Adjuntos de causas y personas al Google Drive de cada estudio (ver drive/almacen.py).
        "default": {"BACKEND": "drive.almacen.Almacen"},
        "staticfiles": {"BACKEND": "config.estaticos.Estaticos"},
    }
TEST_RUNNER = "comun.pruebas.Corredor"
