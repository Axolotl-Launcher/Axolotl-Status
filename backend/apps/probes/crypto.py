"""Fernet helpers for probe credentials."""

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet() -> Fernet:
    key = settings.AXOLOTL.get("SECRET_KEY", "")
    if not key:
        raise ImproperlyConfigured("AXOLOTL_SECRET_KEY is not configured.")
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured(
            "AXOLOTL_SECRET_KEY must be a urlsafe base64-encoded 32-byte key."
        ) from exc


def validate_key() -> None:
    """Fail fast at startup when the configured key is unusable."""
    _fernet()


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt secret: key mismatch or corrupted data.") from exc
