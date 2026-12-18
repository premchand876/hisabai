from datetime import timedelta
import jwt
import pytest
from app.core.security import (create_access_token, create_refresh_token,
                               create_token, decode_token, hash_password,
                               verify_password)

def test_argon2_hash_and_verify():
    h = hash_password("correct horse battery staple")
    assert h != "correct horse battery staple"
    assert verify_password("correct horse battery staple", h) is True
    assert verify_password("wrong password", h) is False

def test_access_token_roundtrip():
    token = create_access_token("user-123")
    payload = decode_token(token, "access")
    assert payload["sub"] == "user-123"
    assert payload["token_type"] == "access"
    assert payload["jti"]

def test_refresh_token_rejected_as_access():
    token = create_refresh_token("user-123")
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token, "access")

def test_expired_token_rejected():
    token = create_token("user-123", "access", timedelta(seconds=-10))
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(token, "access")

def test_tampered_token_rejected():
    token = create_access_token("user-123")
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token + "tamper", "access")
