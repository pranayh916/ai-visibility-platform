"""OIDC authentication & signed session handling (P0-03).

Production and staging MUST use OIDC (`OIDC_ENABLED=true`).
When `OIDC_ENABLED=false` in `development` or `test`, an explicit local development
authentication adapter is available and clearly identified in API responses.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from core.config import Settings

SESSION_COOKIE_NAME = "avp_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 12  # 12 hours


@dataclass(frozen=True)
class AuthenticatedIdentity:
    oidc_subject: str
    email: str
    full_name: str
    auth_mode: str  # "oidc" or "local_dev_adapter"


class SessionManager:
    def __init__(self, secret_key: str) -> None:
        self._serializer = URLSafeTimedSerializer(secret_key=secret_key, salt="avp-session-v1")

    def create_token(self, user_id: str, auth_mode: str) -> str:
        return self._serializer.dumps({"uid": user_id, "mode": auth_mode})

    def verify_token(self, token: str) -> dict[str, str] | None:
        try:
            data = self._serializer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
            if isinstance(data, dict) and "uid" in data:
                return {"uid": str(data["uid"]), "mode": str(data.get("mode", "oidc"))}
            return None
        except (BadSignature, SignatureExpired):
            return None


def is_local_dev_auth_allowed(settings: Settings) -> bool:
    return (not settings.oidc_enabled) and settings.app_env in {"development", "test"}


def build_oidc_login_url(settings: Settings) -> tuple[str, str]:
    """Return (authorization_url, state) for OIDC or local dev adapter."""
    state = secrets.token_urlsafe(24)
    if settings.oidc_enabled:
        discovery_url = f"{settings.oidc_issuer_url.rstrip('/')}/.well-known/openid-configuration"
        resp = httpx.get(discovery_url, timeout=10.0)
        resp.raise_for_status()
        auth_endpoint = resp.json()["authorization_endpoint"]
        params = urlencode(
            {
                "client_id": settings.oidc_client_id,
                "redirect_uri": settings.oidc_redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
            }
        )
        return f"{auth_endpoint}?{params}", state

    if is_local_dev_auth_allowed(settings):
        params = urlencode({"code": "dev-local-code", "state": state})
        return f"{settings.oidc_redirect_uri}?{params}", state

    raise RuntimeError("OIDC is not configured and local development auth is disabled.")


def exchange_code_for_identity(
    settings: Settings,
    code: str,
    dev_email: str | None = None,
    dev_name: str | None = None,
) -> AuthenticatedIdentity:
    """Exchange OIDC authorization code for user identity (or run local dev adapter)."""
    if settings.oidc_enabled:
        discovery_url = f"{settings.oidc_issuer_url.rstrip('/')}/.well-known/openid-configuration"
        disc = httpx.get(discovery_url, timeout=10.0)
        disc.raise_for_status()
        meta = disc.json()
        token_resp = httpx.post(
            meta["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.oidc_redirect_uri,
                "client_id": settings.oidc_client_id,
                "client_secret": settings.oidc_client_secret.get_secret_value(),
            },
            timeout=10.0,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json()["access_token"]
        userinfo_resp = httpx.get(
            meta["userinfo_endpoint"],
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10.0,
        )
        userinfo_resp.raise_for_status()
        info = userinfo_resp.json()
        return AuthenticatedIdentity(
            oidc_subject=str(info["sub"]),
            email=str(info["email"]),
            full_name=str(info.get("name") or info["email"]),
            auth_mode="oidc",
        )

    if is_local_dev_auth_allowed(settings):
        email = (dev_email or "dev-owner@local.invalid").strip().lower()
        name = (dev_name or "Local Dev User").strip()
        return AuthenticatedIdentity(
            oidc_subject=f"dev-local:{email}",
            email=email,
            full_name=name,
            auth_mode="local_dev_adapter",
        )

    raise RuntimeError("OIDC is not configured and local development auth is disabled.")
