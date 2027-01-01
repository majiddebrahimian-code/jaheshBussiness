from pathlib import Path
from django.contrib.messages import constants as messages
import os

try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

IS_PRODUCTION = os.environ.get("DJANGO_ENV") == "production"
DEBUG = os.environ.get("DJANGO_DEBUG", "false" if IS_PRODUCTION else "true").strip().lower() in {"1", "true", "yes", "on"}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "DJANGO_ALLOWED_HOSTS",
        "jaheshbusiness.ir,www.jaheshbusiness.ir,localhost,127.0.0.1",
    ).split(",")
    if host.strip()
]

STATIC_URL = "/static/"
STATICFILES_DIRS = [
    BASE_DIR / "static",
]
STATIC_ROOT = BASE_DIR / "staticsfiles"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.StaticFilesStorage",
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

INSTALLED_APPS = [
    "adminlte3",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_summernote",
    "website",
    "blog",
    "dashboard",
    "content_agent",
]

SWEETIFY_SWEETALERT_LIBRARY = "sweetalert2"

MIDDLEWARE = [
    "myproject.db_connection_cleanup.DatabaseConnectionCleanupMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "myproject.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "website.context_processors.site_settings",
                "website.context_processors.newsletter_form",
                "dashboard.context_processors.user_groups",
            ],
        },
    },
]

WSGI_APPLICATION = "myproject.wsgi.application"

if os.environ.get("DJANGO_ENV") == "production":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ["DB_USER"],
            "PASSWORD": os.environ["DB_PASSWORD"],
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "3306"),
            "CONN_MAX_AGE": 0,
            "OPTIONS": {
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
                "connect_timeout": 10,
            },
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True
CONTENT_AGENT_AUTHOR_ID = 4

LOGIN_URL = "/dashboard/login/"

MESSAGE_TAGS = {
    messages.DEBUG: "info",
    messages.INFO: "info",
    messages.SUCCESS: "success",
    messages.WARNING: "warning",
    messages.ERROR: "error",
}


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "dashboard_audit_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": BASE_DIR / "logs" / "audit.log",
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
        },
    },
    "loggers": {
        "dashboard.audit": {
            "handlers": ["dashboard_audit_file"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

SUMMERNOTE_CONFIG = {
    "lang": "fa-IR",
    "direction": "rtl",
    "height": 380,
    "width": "100%",
}



# Content-agent scheduler. Environment values are integer seconds/counts.
CONTENT_AGENT_INTERVAL_SECONDS = int(os.getenv("CONTENT_AGENT_INTERVAL_SECONDS", "86400"))
CONTENT_AGENT_POLL_SECONDS = int(os.getenv("CONTENT_AGENT_POLL_SECONDS", "60"))
CONTENT_AGENT_LEASE_SECONDS = int(os.getenv("CONTENT_AGENT_LEASE_SECONDS", "3600"))
CONTENT_AGENT_TIMELINE_WINDOW = int(os.getenv("CONTENT_AGENT_TIMELINE_WINDOW", "100"))
CONTENT_AGENT_RUN_LIMIT = int(os.getenv("CONTENT_AGENT_RUN_LIMIT", "10"))
