"""Shared dependencies: rate limiting, Supabase phone-login auth, ownership and admin checks.

Auth is off until SUPABASE_URL (new projects: asymmetric keys, verified with the project's JWKS)
or SUPABASE_JWT_SECRET (legacy HS256 secret) is set. When it is on:
  * a request with a valid `Authorization: Bearer <supabase access token>` acts as that user;
  * farmers created by a logged-in user belong to them and nobody else can read or use them;
  * AUTH_REQUIRED=true rejects requests without a token (except /health and the docs).
/admin always needs either X-Admin-Key = ADMIN_API_KEY or a logged-in phone in ADMIN_PHONES.
"""
import hmac
import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Farmer
from app.services.rate_limit import RateLimiter

log = logging.getLogger(__name__)
ask_limiter = RateLimiter(limit=settings.rate_limit_per_minute, window_seconds=60)


@dataclass(frozen=True)
class AuthUser:
    id: str
    phone: str | None = None
    role: str | None = None


def get_farmer(db: Session, farmer_id: str) -> Farmer:
    farmer = db.get(Farmer, farmer_id)
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found")
    return farmer


def require_rate_limit(key: str) -> None:
    if not ask_limiter.allow(key):
        raise HTTPException(
            status_code=429,
            detail="Too many questions in a minute. Please wait a little and try again.",
        )


@lru_cache
def _jwks_client() -> jwt.PyJWKClient:
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def verify_token(token: str) -> AuthUser:
    """Verify a Supabase access token and return its user. Raises HTTPException(401)."""
    try:
        alg = jwt.get_unverified_header(token).get("alg", "")
        if alg == "HS256":
            if not settings.supabase_jwt_secret:
                raise jwt.InvalidTokenError("HS256 token but SUPABASE_JWT_SECRET is not set")
            key = settings.supabase_jwt_secret
        else:
            if not settings.supabase_url:
                raise jwt.InvalidTokenError(f"{alg} token but SUPABASE_URL is not set")
            key = _jwks_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token, key, algorithms=["HS256", "ES256", "RS256"], audience="authenticated",
            options={"require": ["sub", "exp"]},
        )
    except (jwt.PyJWTError, ValueError) as exc:
        log.info("rejected token: %s", exc)
        raise HTTPException(status_code=401, detail="Please log in again") from exc
    phone = claims.get("phone") or None
    if phone and not phone.startswith("+"):
        phone = "+" + phone  # Supabase stores phone numbers without the plus sign
    role = (claims.get("app_metadata") or {}).get("role")
    return AuthUser(id=claims["sub"], phone=phone, role=role)


def current_user(authorization: str | None = Header(default=None)) -> AuthUser | None:
    if not settings.auth_enabled:
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        if settings.auth_required:
            raise HTTPException(status_code=401, detail="Please log in")
        return None
    return verify_token(authorization.split(" ", 1)[1].strip())


def check_owner(farmer: Farmer, user: AuthUser | None) -> Farmer:
    """A farmer linked to a login is only usable with that login. 404 hides that it exists."""
    if farmer.auth_user_id:
        if user is None:
            raise HTTPException(status_code=401, detail="Please log in")
        if user.id != farmer.auth_user_id:
            raise HTTPException(status_code=404, detail="Farmer not found")
    elif user is not None and settings.auth_required:
        raise HTTPException(status_code=404, detail="Farmer not found")
    return farmer


def owned_farmer(db: Session, farmer_id: str, user: AuthUser | None) -> Farmer:
    return check_owner(get_farmer(db, farmer_id), user)


def require_admin(
    x_admin_key: str | None = Header(default=None),
    user: AuthUser | None = Depends(current_user),
) -> None:
    if settings.admin_api_key and x_admin_key and hmac.compare_digest(x_admin_key, settings.admin_api_key):
        return
    if user and (user.role == "admin" or (user.phone and user.phone in settings.admin_phone_list)):
        return
    if not settings.admin_api_key and not settings.admin_phone_list:
        raise HTTPException(status_code=403, detail="Admin access is not configured (set ADMIN_API_KEY)")
    raise HTTPException(status_code=403, detail="Admin only")


__all__ = ["AuthUser", "current_user", "get_db", "owned_farmer", "require_admin", "require_rate_limit"]
