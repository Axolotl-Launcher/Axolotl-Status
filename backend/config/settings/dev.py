"""Development settings. Never use these values in production."""

import base64
import hashlib

from .base import *  # noqa: F403
from .env import env

DEBUG = True

SECRET_KEY = env("DJANGO_SECRET_KEY") or "dev-only-insecure-secret-key-do-not-deploy"

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# Deterministic Fernet key for local development only. Production requires an
# explicit AXOLOTL_SECRET_KEY.
AXOLOTL["SECRET_KEY"] = (  # noqa: F405
    env("AXOLOTL_SECRET_KEY")
    or base64.urlsafe_b64encode(hashlib.sha256(b"axolotl-dev-only-secret").digest()).decode()
)

if not env("EMAIL_BACKEND") and not env("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
