"""
Configuración de Django para AVN-Solutions / DataChat AI.

Todos los valores sensibles o dependientes del entorno se leen de `backend/.env`
(ver `.env.example`).
"""

from datetime import timedelta
from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Núcleo -----------------------------------------------------------------

SECRET_KEY = config("SECRET_KEY")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
if render_host := config("RENDER_EXTERNAL_HOSTNAME", default=""):  # Render lo define automáticamente
    ALLOWED_HOSTS.append(render_host)

# Modo demo pública: solo el chat con la tienda de ejemplo (sin registro ni conexiones).
DEMO_ONLY = config("DEMO_ONLY", default=False, cast=bool)
# Carpeta con el build de Angular para servirlo desde Django (despliegue en un solo contenedor).
FRONTEND_DIST = config("FRONTEND_DIST", default="")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "api",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "backend.wsgi.application"

# --- Base de datos interna de la app (usuarios, conexiones, chats) -----------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / config("APP_DB_FILE", default="db.sqlite3"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-es"
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if FRONTEND_DIST:
    WHITENOISE_ROOT = FRONTEND_DIST  # sirve index.html, JS, CSS e imágenes de Angular
    WHITENOISE_MAX_AGE = 3600

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    X_FRAME_OPTIONS = "DENY"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- API / Auth --------------------------------------------------------------

CORS_ALLOWED_ORIGINS = config("CORS_ALLOWED_ORIGINS", default="http://localhost:4200", cast=Csv())

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("rest_framework_simplejwt.authentication.JWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_THROTTLE_RATES": {
        "chat": config("THROTTLE_CHAT", default="60/hour"),
        "demo": config("THROTTLE_DEMO", default="20/hour"),
        "auth": config("THROTTLE_AUTH", default="20/hour"),
        "demo_global": config("THROTTLE_DEMO_GLOBAL", default="500/day"),
        "demo_upload": config("THROTTLE_DEMO_UPLOAD", default="6/hour"),
    },
    # Detrás de un proxy (Render) hay que leer la IP real de X-Forwarded-For.
    "NUM_PROXIES": config("NUM_PROXIES", default=None, cast=lambda v: int(v) if v not in (None, "") else None),
    "EXCEPTION_HANDLER": "api.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
}

# --- Cifrado de las contraseñas de las conexiones ----------------------------
# Clave Fernet (base64 de 32 bytes). Si no se define, se deriva de SECRET_KEY.
FIELD_ENCRYPTION_KEY = config("FIELD_ENCRYPTION_KEY", default="")

# --- IA (Groq, gratuito) -----------------------------------------------------

GROQ_API_KEY = config("GROQ_API_KEY", default="")
GROQ_FALLBACK_API_KEY = config("GROQ_FALLBACK_API_KEY", default="")  # de reserva, si Groq rechaza la principal
GROQ_MODEL = config("GROQ_MODEL", default="openai/gpt-oss-120b")
GROQ_FALLBACK_MODEL = config("GROQ_FALLBACK_MODEL", default="qwen/qwen3.8-27b")
AI_SUMMARIZE_RESULTS = config("AI_SUMMARIZE_RESULTS", default=True, cast=bool)
AI_HISTORY_MESSAGES = config("AI_HISTORY_MESSAGES", default=12, cast=int)
AI_SCHEMA_MAX_CHARS = config("AI_SCHEMA_MAX_CHARS", default=12000, cast=int)

# --- Ejecución de SQL sobre las bases de datos de los usuarios ----------------

SQL_MAX_ROWS = config("SQL_MAX_ROWS", default=500, cast=int)
SQL_TIMEOUT_SECONDS = config("SQL_TIMEOUT_SECONDS", default=15, cast=int)

# Las conexiones SQLite solo pueden apuntar a ficheros dentro de estas carpetas
# (evita que alguien lea ficheros arbitrarios del servidor, como db.sqlite3).
SQLITE_ALLOWED_DIRS = [
    (BASE_DIR / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
    for p in config("SQLITE_ALLOWED_DIRS", default="sqlite_databases", cast=Csv())
]

DEMO_DB_PATH = BASE_DIR / "demo" / "demo.sqlite3"

# Ficheros que se suben a la demo (CSV, Excel o SQLite): se convierten en una BD temporal de solo lectura.
DEMO_UPLOAD_DIR = BASE_DIR / "demo" / "uploads"
DEMO_UPLOAD_MAX_MB = config("DEMO_UPLOAD_MAX_MB", default=5, cast=int)
DEMO_UPLOAD_QUESTIONS = config("DEMO_UPLOAD_QUESTIONS", default=3, cast=int)
DEMO_UPLOAD_TTL_MINUTES = config("DEMO_UPLOAD_TTL_MINUTES", default=60, cast=int)
DEMO_UPLOAD_MAX_FILES = config("DEMO_UPLOAD_MAX_FILES", default=40, cast=int)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"api": {"handlers": ["console"], "level": "INFO"}},
}
