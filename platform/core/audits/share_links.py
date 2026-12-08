"""Revocable, expiring public share links with public-only DTO filtering (P1-11)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from core.audits.models import Scorecard, ShareLink
from core.db import set_tenant_rls_context


class ShareLinkError(Exception):
    """Base error for share links."""


class ShareLinkNotFoundError(ShareLinkError):
    """Raised when a share link token or ID does not exist."""


class ShareLinkGoneError(ShareLinkError):
    """Raised when a share link has been revoked or has expired (HTTP 410)."""


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_share_link(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    scorecard_id: uuid.UUID,
    expires_in_hours: int,
    actor_user_id: uuid.UUID | None,
) -> tuple[ShareLink, str]:
    sc = db.scalar(
        select(Scorecard).where(Scorecard.tenant_id == tenant_id, Scorecard.id == scorecard_id)
    )
    if sc is None:
        raise ShareLinkNotFoundError("Scorecard not found.")
    if expires_in_hours < 1 or expires_in_hours > 24 * 90:
        raise ShareLinkError("expires_in_hours must be between 1 and 2160 (90 days).")

    plaintext_token = secrets.token_urlsafe(32)
    link = ShareLink(
        tenant_id=tenant_id,
        scorecard_id=sc.id,
        token_hash=hash_share_token(plaintext_token),
        token_prefix=plaintext_token[:8],
        created_by_user_id=actor_user_id,
        expires_at=datetime.now(UTC) + timedelta(hours=expires_in_hours),
    )
    db.add(link)
    db.flush()
    return link, plaintext_token


def revoke_share_link(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    share_link_id: uuid.UUID,
) -> ShareLink:
    link = db.scalar(
        select(ShareLink).where(ShareLink.tenant_id == tenant_id, ShareLink.id == share_link_id)
    )
    if link is None:
        raise ShareLinkNotFoundError("Share link not found.")
    if link.revoked_at is None:
        link.revoked_at = datetime.now(UTC)
        db.flush()
    return link


def compute_link_status(link: ShareLink) -> str:
    if link.revoked_at is not None:
        return "revoked"
    exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=UTC)
    if exp <= datetime.now(UTC):
        return "expired"
    return "active"


def resolve_public_share_scorecard(db: Session, *, token: str) -> dict[str, Any]:
    """Resolve an unauthenticated share token and return a sanitized public-only scorecard."""
    token_hash = hash_share_token(token)
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

    tenant_id: uuid.UUID | None = None
    scorecard_id: uuid.UUID | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    if dialect == "postgresql":
        row = db.execute(
            text("SELECT id, tenant_id, scorecard_id, expires_at, revoked_at FROM resolve_public_share_link(:h)"),
            {"h": token_hash},
        ).first()
        if row is not None:
            tenant_id = row[1]
            scorecard_id = row[2]
            expires_at = row[3]
            revoked_at = row[4]
    else:
        link = db.scalar(select(ShareLink).where(ShareLink.token_hash == token_hash))
        if link is not None:
            tenant_id = link.tenant_id
            scorecard_id = link.scorecard_id
            expires_at = link.expires_at
            revoked_at = link.revoked_at

    if tenant_id is None or scorecard_id is None or expires_at is None:
        raise ShareLinkNotFoundError("Share link not found.")

    if revoked_at is not None:
        raise ShareLinkGoneError("This share link has been revoked.")

    exp_utc = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)
    if exp_utc <= datetime.now(UTC):
        raise ShareLinkGoneError("This share link has expired.")

    set_tenant_rls_context(db, tenant_id)
    sc = db.scalar(
        select(Scorecard).where(Scorecard.tenant_id == tenant_id, Scorecard.id == scorecard_id)
    )
    if sc is None:
        raise ShareLinkNotFoundError("Shared scorecard is no longer available.")

    payload = dict(sc.scorecard_payload)
    # Strip all internal IDs, evidence references, and private tenant details
    return {
        "business_name": sc.business_name,
        "trade_category": payload.get("trade_category"),
        "city": payload.get("city"),
        "state": payload.get("state"),
        "reporting_period": sc.reporting_period,
        "generated_at": payload.get("generated_at"),
        "share_of_answers": payload.get("share_of_answers", {}),
        "competitor_comparisons": payload.get("competitor_comparisons", []),
        "provider_comparisons": payload.get("provider_comparisons", {}),
        "recommendations": payload.get("recommendations", []),
        "methodology": payload.get("methodology", ""),
        "limitations": payload.get("limitations", ""),
    }
