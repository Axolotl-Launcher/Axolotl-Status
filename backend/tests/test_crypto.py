"""Tests for credential encryption and push token hashing."""

from apps.accounts.models import APIToken
from apps.probes.crypto import decrypt, encrypt
from apps.probes.tokens import generate_push_token, hash_push_token


def test_fernet_roundtrip_hides_plaintext():
    ciphertext = encrypt("super-secret-value")

    assert ciphertext != "super-secret-value"
    assert decrypt(ciphertext) == "super-secret-value"


def test_push_token_is_random_and_hashed():
    plaintext, digest, prefix = generate_push_token()

    assert len(plaintext) >= 32
    assert prefix == plaintext[:8]
    assert digest == hash_push_token(plaintext)
    assert digest != plaintext


def test_api_token_hashing_is_deterministic():
    assert APIToken.hash_key("abc") == APIToken.hash_key("abc")
    assert APIToken.hash_key("abc") != APIToken.hash_key("abd")
