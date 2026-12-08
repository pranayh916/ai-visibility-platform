"""Symmetric encryption for stored integration OAuth credentials (P1-01)."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from core.config import Settings


class CredentialEncryptionError(RuntimeError):
    """Raised when integration credentials cannot be encrypted or decrypted."""


def _resolve_fernet(settings: Settings) -> Fernet:
    raw_key = settings.integration_token_encryption_key.get_secret_value().strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception as exc:
            raise CredentialEncryptionError("Invalid INTEGRATION_TOKEN_ENCRYPTION_KEY format.") from exc

    if settings.app_env in {"staging", "production"}:
        raise CredentialEncryptionError(
            "INTEGRATION_TOKEN_ENCRYPTION_KEY is required in staging and production."
        )

    # Deterministic dev/test-only key derived from session_secret_key
    digest = hashlib.sha256(settings.session_secret_key.get_secret_value().encode("utf-8")).digest()
    derived_key = base64.urlsafe_b64encode(digest)
    return Fernet(derived_key)


def encrypt_credentials(payload: dict[str, Any], settings: Settings) -> str:
    """Encrypt a credentials dict to a Fernet token string."""
    fernet = _resolve_fernet(settings)
    raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return fernet.encrypt(raw_bytes).decode("utf-8")


def decrypt_credentials(token: str, settings: Settings) -> dict[str, Any]:
    """Decrypt a Fernet token string back into a credentials dict."""
    fernet = _resolve_fernet(settings)
    try:
        decrypted = fernet.decrypt(token.encode("utf-8"))
        data = json.loads(decrypted.decode("utf-8"))
        if not isinstance(data, dict):
            raise CredentialEncryptionError("Decrypted credentials payload is not a JSON object.")
        return data
    except InvalidToken as exc:
        raise CredentialEncryptionError("Failed to decrypt stored integration credentials.") from exc
