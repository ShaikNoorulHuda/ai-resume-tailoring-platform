import uuid
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import settings
from app.core.timeutil import utcnow

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: str) -> str:
    now = utcnow()
    payload = {
        "sub": user_id,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])


def create_refresh_token() -> tuple[str, str, datetime]:
    """Raw refresh tokens are opaque random strings (not JWTs) so a stolen
    DB row (the hash) can't be used to mint a valid token, and lookup is by
    hash comparison rather than a fast-but-forgeable equality check."""
    raw = str(uuid.uuid4()) + str(uuid.uuid4())
    token_hash = _hasher.hash(raw)
    expires_at = utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    return raw, token_hash, expires_at


def verify_refresh_token(raw: str, token_hash: str) -> bool:
    try:
        return _hasher.verify(token_hash, raw)
    except VerifyMismatchError:
        return False
