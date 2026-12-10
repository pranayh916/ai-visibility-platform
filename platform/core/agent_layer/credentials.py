"""Agent API credential management, authentication, and sliding-window rate limiting (Phase 4)."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from core.agent_layer.models import AgentCredential
from core.db import set_tenant_rls_context
from core.identity.service import record_audit_event


class AgentCredentialError(ValueError):
    """Domain error for agent credential management."""


class AgentAuthError(PermissionError):
    """Raised when an agent credential is missing, invalid, revoked, expired, or out of scope."""


class AgentRateLimitError(RuntimeError):
    """Raised when an agent credential exceeds its per-minute request limit."""


@dataclass(frozen=True)
class AuthenticatedAgent:
    credential_id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID | None
    rate_limit_per_minute: int


_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, list[float]] = {}


def reset_rate_limits() -> None:
    """Clear in-memory rate limit buckets (used in automated tests)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def check_agent_rate_limit(credential_id: uuid.UUID, limit_per_minute: int) -> None:
    """Enforce per-credential sliding 60-second rate limit."""
    now = time.monotonic()
    cutoff = now - 60.0
    key = str(credential_id)
    with _RATE_LOCK:
        timestamps = [t for t in _RATE_BUCKETS.get(key, []) if t > cutoff]
        if len(timestamps) >= max(1, limit_per_minute):
            _RATE_BUCKETS[key] = timestamps
            raise AgentRateLimitError(
                f"Rate limit exceeded ({limit_per_minute} requests per minute)."
            )
        timestamps.append(now)
        _RATE_BUCKETS[key] = timestamps


def hash_agent_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def create_agent_credential(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    name: str,
    business_id: uuid.UUID | None = None,
    scopes: list[str] | None = None,
    rate_limit_per_minute: int = 60,
    expires_in_days: int | None = None,
) -> tuple[AgentCredential, str]:
    set_tenant_rls_context(db, tenant_id)
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise AgentCredentialError("Credential name must be at least 2 characters.")
    if rate_limit_per_minute < 1 or rate_limit_per_minute > 6000:
        raise AgentCredentialError("rate_limit_per_minute must be between 1 and 6000.")

    plaintext_key = f"avp_ag_{secrets.token_urlsafe(32)}"
    expires_at = (
        datetime.now(UTC) + timedelta(days=expires_in_days)
        if expires_in_days is not None
        else None
    )
    cred = AgentCredential(
        tenant_id=tenant_id,
        business_id=business_id,
        name=clean_name,
        key_prefix=plaintext_key[:14],
        key_hash=hash_agent_key(plaintext_key),
        scopes=scopes or ["agent:read"],
        rate_limit_per_minute=rate_limit_per_minute,
        status="active",
        expires_at=expires_at,
        created_by_user_id=actor_user_id,
    )
    db.add(cred)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="agent_credential.created",
        resource_type="agent_credential",
        resource_id=str(cred.id),
        details={
            "name": clean_name,
            "business_id": str(business_id) if business_id else None,
            "key_prefix": cred.key_prefix,
        },
    )
    return cred, plaintext_key


def list_agent_credentials(
    db: Session, *, tenant_id: uuid.UUID, business_id: uuid.UUID | None = None
) -> list[AgentCredential]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(AgentCredential).where(AgentCredential.tenant_id == tenant_id)
    if business_id is not None:
        stmt = stmt.where(AgentCredential.business_id == business_id)
    stmt = stmt.order_by(AgentCredential.created_at.desc())
    return list(db.scalars(stmt).all())


def revoke_agent_credential(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    credential_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> AgentCredential:
    set_tenant_rls_context(db, tenant_id)
    cred = db.scalar(
        select(AgentCredential).where(
            AgentCredential.tenant_id == tenant_id, AgentCredential.id == credential_id
        )
    )
    if cred is None:
        raise AgentCredentialError("Agent credential not found.")
    if cred.status != "revoked":
        cred.status = "revoked"
        cred.revoked_at = datetime.now(UTC)
        cred.revoked_by_user_id = actor_user_id
        db.flush()
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            event_type="agent_credential.revoked",
            resource_type="agent_credential",
            resource_id=str(cred.id),
            details={"key_prefix": cred.key_prefix},
        )
    return cred


def authenticate_agent_key(
    db: Session,
    *,
    raw_key: str,
    requested_business_id: uuid.UUID | None = None,
) -> AuthenticatedAgent:
    """Authenticate an external agent API key, enforce status/expiry/scope/rate-limit, and bind RLS."""
    if not raw_key or not raw_key.startswith("avp_ag_"):
        raise AgentAuthError("Invalid agent API key format.")

    key_hash = hash_agent_key(raw_key)
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

    cred_id: uuid.UUID | None = None
    tenant_id: uuid.UUID | None = None
    cred_business_id: uuid.UUID | None = None
    rate_limit = 60
    cred_status = ""
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    if dialect == "postgresql":
        row = db.execute(
            text(
                "SELECT id, tenant_id, business_id, rate_limit_per_minute, status, expires_at, revoked_at "
                "FROM resolve_agent_credential(:h)"
            ),
            {"h": key_hash},
        ).first()
        if row is not None:
            cred_id = uuid.UUID(str(row[0]))
            tenant_id = uuid.UUID(str(row[1]))
            cred_business_id = uuid.UUID(str(row[2])) if row[2] is not None else None
            rate_limit = int(row[3])
            cred_status = str(row[4])
            expires_at = row[5]
            revoked_at = row[6]
    else:
        cred = db.scalar(select(AgentCredential).where(AgentCredential.key_hash == key_hash))
        if cred is not None:
            cred_id = cred.id
            tenant_id = cred.tenant_id
            cred_business_id = cred.business_id
            rate_limit = cred.rate_limit_per_minute
            cred_status = cred.status
            expires_at = cred.expires_at
            revoked_at = cred.revoked_at

    if cred_id is None or tenant_id is None:
        raise AgentAuthError("Invalid agent API key.")
    if cred_status != "active" or revoked_at is not None:
        raise AgentAuthError("Agent API key has been revoked.")
    if expires_at is not None:
        exp_utc = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)
        if exp_utc <= datetime.now(UTC):
            raise AgentAuthError("Agent API key has expired.")

    if (
        requested_business_id is not None
        and cred_business_id is not None
        and cred_business_id != requested_business_id
    ):
        raise AgentAuthError("Agent API key is not authorized for this business.")

    check_agent_rate_limit(cred_id, rate_limit)
    set_tenant_rls_context(db, tenant_id)

    cred_row = db.scalar(
        select(AgentCredential).where(
            AgentCredential.tenant_id == tenant_id, AgentCredential.id == cred_id
        )
    )
    if cred_row is not None:
        cred_row.last_used_at = datetime.now(UTC)
        db.flush()

    return AuthenticatedAgent(
        credential_id=cred_id,
        tenant_id=tenant_id,
        business_id=cred_business_id,
        rate_limit_per_minute=rate_limit,
    )
