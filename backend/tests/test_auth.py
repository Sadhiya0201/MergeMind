
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend.app import auth


@pytest.fixture
def signing_setup(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()
    user_id = str(uuid.uuid4())

    def make_token(**overrides):
        now = int(time.time())
        claims = {
            "sub": user_id,
            "iss": auth.SUPABASE_ISSUER,
            "aud": "authenticated",
            "role": "authenticated",
            "iat": now,
            "exp": now + 300,
        }
        claims.update(overrides)

        return jwt.encode(
            claims,
            private_key,
            algorithm="ES256",
            headers={"kid": "test-key"},
        )

    class FakeSigningKey:
        key = public_key

    monkeypatch.setattr(
        auth.jwks_client,
        "get_signing_key_from_jwt",
        lambda token: FakeSigningKey(),
    )

    return make_token, user_id


def test_valid_token_returns_claims(signing_setup):
    make_token, user_id = signing_setup
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=make_token(),
    )

    result = auth.get_current_user(credentials)

    assert result["sub"] == user_id
    assert result["role"] == "authenticated"


def test_missing_token_returns_401():
    with pytest.raises(HTTPException) as error:
        auth.get_current_user(None)

    assert error.value.status_code == 401


def test_expired_token_returns_401(signing_setup):
    make_token, _ = signing_setup
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=make_token(exp=int(time.time()) - 60),
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(credentials)

    assert error.value.status_code == 401


def test_wrong_issuer_returns_401(signing_setup):
    make_token, _ = signing_setup
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=make_token(iss="https://wrong.example.com"),
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(credentials)

    assert error.value.status_code == 401


def test_wrong_audience_returns_401(signing_setup):
    make_token, _ = signing_setup
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=make_token(aud="wrong-audience"),
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(credentials)

    assert error.value.status_code == 401


def test_invalid_signature_returns_401(signing_setup):
    make_token, _ = signing_setup

    other_private_key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": auth.SUPABASE_ISSUER,
            "aud": "authenticated",
            "role": "authenticated",
            "iat": int(time.time()),
            "exp": int(time.time()) + 300,
        },
        other_private_key,
        algorithm="ES256",
        headers={"kid": "test-key"},
    )

    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(credentials)

    assert error.value.status_code == 401

