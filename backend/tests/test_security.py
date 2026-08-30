import time

import jwt
import pytest

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    verify_password,
    verify_refresh_token,
)


def test_password_hash_and_verify_roundtrip():
    hashed = hash_password("correct-horse-battery-staple")
    assert hashed != "correct-horse-battery-staple"
    assert verify_password("correct-horse-battery-staple", hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_access_token_roundtrip():
    token = create_access_token("user-123")
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["type"] == "access"


def test_access_token_rejects_tampering():
    token = create_access_token("user-123")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token + "tampered")


def test_refresh_token_hash_roundtrip():
    raw, token_hash, expires_at = create_refresh_token()
    assert raw != token_hash
    assert verify_refresh_token(raw, token_hash) is True
    assert verify_refresh_token("wrong-token", token_hash) is False
    assert expires_at > __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
