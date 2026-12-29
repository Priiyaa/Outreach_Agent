"""Who is calling the API.

Two modes, chosen by configuration:
  - single (no NEON_AUTH_JWKS_URL): one person's board, as before sign-in existed. Everyone reading is treated as the
    owner; writes need WRITE_TOKEN when one is set (the "Unlock editing" code). Local development runs this way.
  - neon (NEON_AUTH_JWKS_URL set): people sign in with Neon Auth. The board sends the short-lived token Neon Auth
    issues (EdDSA, 15 minutes); it is checked here against Neon's public keys. No token = signed out: the public,
    read-only board. The account whose email is OWNER_EMAIL is the owner (profile "me", the board's own data).

In both modes a request carrying WRITE_TOKEN as its bearer acts as the owner, so scripts and the CLI keep working.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from fastapi import Header, HTTPException

from ..core.config import settings

OWNER = "me"  # the owner's profile id: the board's original data lives under it


@dataclass(frozen=True)
class Identity:
    key: str  # profile id: "me" for the owner, "u_<account id>" for anyone else
    email: str = ""
    is_owner: bool = False


def auth_mode() -> str:
    return "neon" if settings.neon_auth_jwks_url else "single"


@lru_cache(maxsize=4)
def _jwks(url: str):
    import jwt

    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def verify_token(token: str) -> Optional[dict]:
    """The claims of a valid Neon Auth token, else None (wrong signature, expired, not a token)."""
    import jwt

    if token.count(".") != 2:
        return None
    try:
        key = _jwks(settings.neon_auth_jwks_url).get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["EdDSA"], options={"verify_aud": False, "require": ["exp", "sub"]})
    except Exception:  # bad signature, expired, unknown key, JWKS unreachable: treated as signed out
        return None


def identity_from_claims(claims: dict) -> Identity:
    email = str(claims.get("email") or "").strip().lower()
    owner = bool(settings.owner_email) and email == settings.owner_email.strip().lower()
    return Identity(key=OWNER if owner else f"u_{claims['sub']}", email=email, is_owner=owner)


def current_identity(authorization: Optional[str] = Header(None)) -> Optional[Identity]:
    """The caller, or None when signed out (only possible in neon mode)."""
    bearer = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    if settings.write_token and bearer and hmac.compare_digest(bearer, settings.write_token):
        return Identity(key=OWNER, is_owner=True)
    if auth_mode() == "single":
        return Identity(key=OWNER, is_owner=True)  # one person's board: reads are theirs; writes check the code
    if not bearer:
        return None  # a visitor: the public board
    claims = verify_token(bearer)
    if claims is None:
        # A token that doesn't check out (expired, or the keys couldn't be fetched while the API woke up) used to get
        # the public board without a word: no scores, while the page showed you signed in. Saying so lets the page
        # fetch a fresh token and ask again.
        raise HTTPException(status_code=401, detail="Your sign-in has expired. Refresh the page or sign in again.")
    return identity_from_claims(claims)


def require_person(authorization: Optional[str], identity: Optional[Identity]) -> Identity:
    """The caller, who must be allowed to change things: signed in (neon mode), or holding the access code when the
    single-person board has one."""
    if auth_mode() == "neon":
        if identity is None:
            raise HTTPException(status_code=401, detail="Sign in to do this.")
        return identity
    token = settings.write_token
    if token and not (authorization and hmac.compare_digest(authorization, f"Bearer {token}")):
        raise HTTPException(status_code=401, detail="Editing is locked. Enter the access code.")
    return Identity(key=OWNER, is_owner=True)
