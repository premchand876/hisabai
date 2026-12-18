"""Argon2 password hashing (pwdlib) and JWT helpers (PyJWT).

Phase 1 provides primitives only; auth endpoints arrive in Phase 2.
Access and refresh tokens are distinguishable by token_type and a token of
the wrong type is always rejected.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
import jwt
from pwdlib import PasswordHash
from app.core.config import settings

_password_hash = PasswordHash.recommended()  # Argon2id

def hash_password(password: str) -> str:
    return _password_hash.hash(password)

def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:
        return False

def create_token(subject: str, token_type: str, expires_delta: timedelta,
                 extra: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(subject), "token_type": token_type, "iat": now,
               "exp": now + expires_delta, "jti": uuid.uuid4().hex}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.effective_secret_key, algorithm=settings.jwt_algorithm)

def create_access_token(subject: str, extra: dict | None = None) -> str:
    return create_token(subject, "access",
                        timedelta(minutes=settings.access_token_expire_minutes), extra)

def create_refresh_token(subject: str) -> str:
    return create_token(subject, "refresh",
                        timedelta(days=settings.refresh_token_expire_days))

def decode_token(token: str, expected_type: str) -> dict:
    """Verify signature, expiry, algorithm and token_type. Raises jwt.PyJWTError."""
    payload = jwt.decode(token, settings.effective_secret_key,
                         algorithms=[settings.jwt_algorithm])
    if payload.get("token_type") != expected_type:
        raise jwt.InvalidTokenError(f"expected {expected_type} token")
    if not payload.get("sub"):
        raise jwt.InvalidTokenError("missing subject")
    return payload


def hash_token(token: str) -> str:
    """SHA-256 for opaque one-time/refresh tokens; raw tokens are never stored."""
    return hashlib.sha256(token.encode()).hexdigest()

def generate_opaque_token() -> str:
    return secrets.token_urlsafe(48)
