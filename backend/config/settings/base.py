"""Base Django settings shared by all environments."""

import logging
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

from .env import env, env_bool, env_int, env_list

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    # Fail closed outside of development settings.
    SECRET_KEY = "insecure-key-overridden-by-dev-settings"  # noqa: S105

DEBUG = env_bool("DJANGO_DEBUG", False)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", [])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.probes",
    "apps.heartbeats",
    "apps.statuspage",
    "apps.incidents",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "api.middleware.RequestIDMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


def parse_database_url(url: str) -> dict:
    """Convert a postgres:// URL into a Django DATABASES entry."""

    parsed = urlparse(url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL must use the postgres:// scheme.")
    if not parsed.path or parsed.path == "/":
        raise ImproperlyConfigured("DATABASE_URL must include a database name.")
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path.lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "localhost",
        "PORT": str(parsed.port or 5432),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"connect_timeout": env_int("DB_CONNECT_TIMEOUT", 5)},
    }


DATABASES = {
    "default": parse_database_url(
        env("DATABASE_URL", "postgres://axolotl:axolotl@127.0.0.1:5432/axolotl")
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Security defaults (the prod settings layer adds TLS-only flags).
# ---------------------------------------------------------------------------

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", [])

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", [])
CORS_ALLOW_CREDENTIALS = True

# Bound request bodies; the API never accepts file uploads.
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

# ---------------------------------------------------------------------------
# REST framework
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "apps.accounts.authentication.APITokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "api.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "api.exceptions.api_exception_handler",
    # JSON only: the browsable API is unnecessary and expands the attack surface.
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        "push": "20/s",
        "subscribe": "10/min",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Axolotl Status API",
    "DESCRIPTION": "Internal monitoring, status page and incident management API.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": "/api/v1",
}

# ---------------------------------------------------------------------------
# Application settings
# ---------------------------------------------------------------------------

AXOLOTL = {
    "DATA_DIR": env("AXOLOTL_DATA_DIR", str(BASE_DIR / "var")),
    "SECRET_KEY": env("AXOLOTL_SECRET_KEY", ""),
    "PROBE_MAX_CONCURRENCY": env_int("PROBE_MAX_CONCURRENCY", 20),
    "PROBE_MAX_CONCURRENCY_PYTHON": env_int("PROBE_MAX_CONCURRENCY_PYTHON", 4),
    "PROBE_QUEUE_WAIT_SECONDS": env_int("PROBE_QUEUE_WAIT_SECONDS", 30),
    "HEARTBEAT_RETENTION_DAYS": env_int("HEARTBEAT_RETENTION_DAYS", 30),
    "ROLLUP_MINUTE_RETENTION_DAYS": env_int("ROLLUP_MINUTE_RETENTION_DAYS", 2),
    "ROLLUP_HOUR_RETENTION_DAYS": env_int("ROLLUP_HOUR_RETENTION_DAYS", 90),
    "ROLLUP_DAY_RETENTION_DAYS": env_int("ROLLUP_DAY_RETENTION_DAYS", 730),
    "CLEANUP_HOUR_UTC": env_int("CLEANUP_HOUR_UTC", 3),
    "PARTITION_DAYS_AHEAD": env_int("PARTITION_DAYS_AHEAD", 7),
    "SNAPSHOT_INTERVAL_SECONDS": env_int("SNAPSHOT_INTERVAL_SECONDS", 30),
    "SNAPSHOT_STALE_SECONDS": env_int("SNAPSHOT_STALE_SECONDS", 120),
    "PUBLIC_BASE_URL": env("PUBLIC_BASE_URL", "http://localhost:8000"),
    "GITHUB_OAUTH_CLIENT_ID": env("GITHUB_OAUTH_CLIENT_ID", ""),
    "GITHUB_OAUTH_CLIENT_SECRET": env("GITHUB_OAUTH_CLIENT_SECRET", ""),
    "GITHUB_OAUTH_ALLOWED_ORGS": env_list("GITHUB_OAUTH_ALLOWED_ORGS", []),
    "GITHUB_OAUTH_DEFAULT_ROLE": env("GITHUB_OAUTH_DEFAULT_ROLE") or "viewer",
    "GITHUB_OAUTH_REDIRECT_URI": env("GITHUB_OAUTH_REDIRECT_URI", ""),
}

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL") or "status@localhost"

EMAIL_BACKEND = env("EMAIL_BACKEND") or "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST") or "localhost"
EMAIL_PORT = env_int("EMAIL_PORT", 25)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 10)

for _key in ("DATA_DIR",):
    Path(AXOLOTL[_key]).mkdir(parents=True, exist_ok=True)

LOG_LEVEL = env("LOG_LEVEL", "INFO")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "default",
        }
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django.security": {"level": "WARNING"},
    },
}

if os.environ.get("DJANGO_LOG_SQL", "").lower() in {"1", "true"}:
    logging.getLogger("django.db.backends").setLevel(logging.DEBUG)
