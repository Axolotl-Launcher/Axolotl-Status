"""Push token generation; only the hash is stored."""

import secrets
from hashlib import sha256


def generate_push_token() -> tuple[str, str, str]:
    """Return ``(plaintext, hash, prefix)``."""
    plaintext = secrets.token_urlsafe(32)
    return plaintext, hash_push_token(plaintext), plaintext[:8]


def hash_push_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()
