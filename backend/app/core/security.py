from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
import logging
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError, PyJWK, PyJWKClient

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AppError,
    ForbiddenError,
    InternalServerError,
    UnauthenticatedError,
)
from app.db.repositories import ProfileRepository
from app.db.supabase_client import get_supabase_client
from app.schemas.common import UserRole

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)

_SYMMETRIC_ALGORITHMS = ("HS256",)
_ASYMMETRIC_ALGORITHMS = ("ES256",)
_SUPPORTED_ALGORITHMS = frozenset((*_SYMMETRIC_ALGORITHMS, *_ASYMMETRIC_ALGORITHMS))
_EXPECTED_AUDIENCE = "authenticated"


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID
    email: str
    role: UserRole
    full_name: str | None
    college: str | None
    created_at: datetime
    profile: dict[str, Any] = field(default_factory=dict)


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True)


def verify_supabase_jwt(token: str, settings: Settings) -> dict[str, Any]:
    """Verify a Supabase access JWT using server-configured HS256 secret or asymmetric JWKS."""
    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise UnauthenticatedError("Invalid authentication token.") from exc

    raw_alg = header.get("alg")
    if not isinstance(raw_alg, str) or not raw_alg.strip():
        raise UnauthenticatedError("Authentication token is missing a valid algorithm.")

    alg = raw_alg.strip()
    if alg.lower() == "none" or alg not in _SUPPORTED_ALGORITHMS:
        raise UnauthenticatedError("Unsupported or unsigned authentication token algorithm.")

    secret = settings.supabase_jwt_secret.strip()
    jwks_url = settings.effective_jwks_url
    expected_issuer = settings.expected_jwt_issuer
    if not secret and not jwks_url:
        raise InternalServerError(
            "Supabase JWT verification is not configured (set SUPABASE_JWT_SECRET or SUPABASE_URL)."
        )

    if alg in _SYMMETRIC_ALGORITHMS and not secret:
        raise UnauthenticatedError(
            "Symmetric JWTs are not supported by the current server configuration."
        )
    if alg not in _SYMMETRIC_ALGORITHMS and not jwks_url:
        raise UnauthenticatedError(
            "Asymmetric JWTs are not supported by the current server configuration."
        )

    if not expected_issuer:
        raise InternalServerError(
            "Supabase JWT issuer verification is not configured (set SUPABASE_URL)."
        )

    decode_options = {"require": ["sub", "exp", "iss", "aud"]}

    try:
        if alg in _SYMMETRIC_ALGORITHMS:
            claims = jwt.decode(
                token,
                secret,
                algorithms=list(_SYMMETRIC_ALGORITHMS),
                issuer=expected_issuer,
                audience=_EXPECTED_AUDIENCE,
                options=decode_options,
            )
        else:
            raw_kid = header.get("kid")
            if not isinstance(raw_kid, str) or not raw_kid.strip():
                raise UnauthenticatedError("Authentication token is missing a valid key ID.")

            signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
            if (
                not isinstance(signing_key, PyJWK)
                or signing_key.algorithm_name not in _ASYMMETRIC_ALGORITHMS
                or signing_key.algorithm_name != alg
            ):
                raise UnauthenticatedError("Signing key algorithm mismatch.")

            claims = jwt.decode(
                token,
                signing_key,
                algorithms=list(_ASYMMETRIC_ALGORITHMS),
                issuer=expected_issuer,
                audience=_EXPECTED_AUDIENCE,
                options=decode_options,
            )
    except (UnauthenticatedError, InternalServerError):
        raise
    except jwt.ExpiredSignatureError as exc:
        raise UnauthenticatedError("Authentication token has expired.") from exc
    except InvalidTokenError as exc:
        raise UnauthenticatedError("Invalid authentication token.") from exc
    except Exception as exc:
        raise UnauthenticatedError("Could not verify authentication token.") from exc

    return claims


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """FastAPI dependency that validates the Bearer JWT and loads the user's profile."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthenticatedError("Missing or invalid Authorization Bearer header.")

    claims = verify_supabase_jwt(credentials.credentials, settings)

    try:
        user_id = UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise UnauthenticatedError("Token is missing a valid subject claim.") from exc

    email = claims.get("email")
    if not email or not isinstance(email, str):
        raise UnauthenticatedError("Token is missing a valid email claim.")

    try:
        client = get_supabase_client(settings)
        profile = ProfileRepository(client).get_by_id(user_id)
    except AppError:
        raise
    except Exception as exc:
        logger.exception(
            "Failed to load profile during authentication: %s (code=%s)",
            type(exc).__name__,
            getattr(exc, "code", None),
        )
        raise InternalServerError("Failed to load user profile.") from exc

    if profile is None:
        raise UnauthenticatedError("User profile does not exist.")

    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole(profile["role"]),
        full_name=profile.get("full_name"),
        college=profile.get("college"),
        created_at=datetime.fromisoformat(str(profile["created_at"]).replace("Z", "+00:00")),
        profile=dict(profile),
    )


def require_admin(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """FastAPI dependency restricting access to admin users."""
    if current_user.role != UserRole.ADMIN:
        raise ForbiddenError("Admin role is required for this endpoint.")
    return current_user
