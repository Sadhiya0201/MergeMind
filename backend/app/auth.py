import os
import uuid
from typing import Any, Dict, Optional

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")

if not SUPABASE_URL:
    raise RuntimeError("SUPABASE_URL is not configured.")

SUPABASE_ISSUER = f"{SUPABASE_URL}/auth/v1"
SUPABASE_JWKS_URL = f"{SUPABASE_ISSUER}/.well-known/jwks.json"

ALLOWED_ALGORITHMS = ["ES256"]

bearer_scheme = HTTPBearer(auto_error=False)

jwks_client = jwt.PyJWKClient(
    SUPABASE_JWKS_URL,
    cache_keys=True,
    timeout=10,
)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict[str, Any]:
    """
    Verify a Supabase ES256 access token and return its validated claims.
    """

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=ALLOWED_ALGORITHMS,
            audience="authenticated",
            issuer=SUPABASE_ISSUER,
            options={
                "require": ["exp", "sub", "iss", "aud", "role"],
            },
        )

        if claims.get("role") != "authenticated":
            raise jwt.InvalidTokenError("Unexpected token role.")

        user_id = claims.get("sub")

        if not isinstance(user_id, str):
            raise jwt.InvalidTokenError("Invalid user identifier.")

        try:
            uuid.UUID(user_id)
        except ValueError as exc:
            raise jwt.InvalidTokenError("Invalid user identifier.") from exc

        return claims

    except jwt.PyJWKClientError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verification service is unavailable.",
        )

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
