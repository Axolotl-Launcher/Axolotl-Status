"""Production settings: fail closed when required configuration is missing."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .env import env_list, env_required

DEBUG = False

SECRET_KEY = env_required("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be at least 50 characters in production.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", [])
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set in production.")

if not AXOLOTL.get("SECRET_KEY"):  # noqa: F405
    raise ImproperlyConfigured(
        "AXOLOTL_SECRET_KEY must be set in production (Fernet key for probe credentials)."
    )
if AXOLOTL["SECRET_KEY"] == SECRET_KEY:  # noqa: F405
    raise ImproperlyConfigured("AXOLOTL_SECRET_KEY must differ from DJANGO_SECRET_KEY.")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", [])
if not CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured("CSRF_TRUSTED_ORIGINS must be set in production.")
