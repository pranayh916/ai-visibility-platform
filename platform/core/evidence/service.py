"""Evidence Management service with secure tenant-scoped object storage & human review (Phase 2 Module B)."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import Settings, get_settings
from core.db import set_tenant_rls_context
from core.evidence.models import EvidenceObject, EvidenceRecord
from core.evidence.storage import (
    ObjectStorage,
    StorageError,
    create_object_storage,
)
from core.identity.service import record_audit_event

VALID_EVIDENCE_TYPES = frozenset(
    {
        "official_website",
        "business_document",
        "license_certification",
        "registration_document",
        "official_profile",
        "authorized_api",
        "user_submitted",
        "uploaded_file",
        "other",
    }
)

VALID_EVIDENCE_REVIEW_STATUSES = frozenset({"verified", "rejected", "expired"})


class EvidenceServiceError(ValueError):
    """Domain error for evidence management operations."""


def sanitize_filename(raw_name: str | None) -> str:
    """Strip directory components and unsafe characters to prevent path traversal."""
    if not raw_name:
        return "evidence.bin"
    base = Path(raw_name.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:200] or "evidence.bin"


def create_evidence_record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    evidence_type: str,
    source_name: str,
    source_url: str | None = None,
    notes: str | None = None,
    expires_at: datetime | None = None,
    content_text: str | None = None,
) -> EvidenceRecord:
    """Create a URL or documented evidence record. Always starts as `unverified`."""
    set_tenant_rls_context(db, tenant_id)
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise EvidenceServiceError(f"Unsupported evidence_type '{evidence_type}'.")

    raw_bytes = (content_text or source_url or source_name).encode("utf-8")
    digest = hashlib.sha256(raw_bytes).hexdigest()

    rec = EvidenceRecord(
        tenant_id=tenant_id,
        business_id=business_id,
        source_type=evidence_type,
        source_ref=source_url.strip() if source_url else f"manual://{source_name.strip()}",
        content_sha256=digest,
        metadata_json={"source_name": source_name.strip(), "has_inline_text": bool(content_text)},
        evidence_type=evidence_type,
        source_name=source_name.strip(),
        uploaded_by_user_id=actor_user_id,
        last_checked_at=datetime.now(UTC),
        verification_status="unverified",
        expires_at=expires_at,
        notes=notes,
    )
    db.add(rec)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="evidence.created",
        resource_type="evidence_record",
        resource_id=str(rec.id),
        details={"business_id": str(business_id), "evidence_type": evidence_type, "sha256": digest},
    )
    return rec


def upload_evidence_file(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    data: bytes,
    filename: str,
    content_type: str,
    evidence_type: str = "uploaded_file",
    source_name: str | None = None,
    notes: str | None = None,
    expires_at: datetime | None = None,
    storage: ObjectStorage | None = None,
    settings: Settings | None = None,
) -> EvidenceRecord:
    """Validate and upload a file to tenant-scoped object storage. Always starts `unverified`."""
    set_tenant_rls_context(db, tenant_id)
    if evidence_type not in VALID_EVIDENCE_TYPES:
        raise EvidenceServiceError(f"Unsupported evidence_type '{evidence_type}'.")

    safe_name = sanitize_filename(filename)
    store = storage or create_object_storage(settings or get_settings())
    try:
        meta = store.put_object(tenant_id=tenant_id, data=data, content_type=content_type)
    except StorageError as exc:
        raise EvidenceServiceError(str(exc)) from exc

    # Reuse existing EvidenceObject if identical content hash already stored for this tenant
    obj = db.scalar(
        select(EvidenceObject).where(
            EvidenceObject.tenant_id == tenant_id,
            EvidenceObject.object_key == meta.object_key,
        )
    )
    if obj is None:
        obj = EvidenceObject(
            tenant_id=tenant_id,
            object_key=meta.object_key,
            content_sha256=meta.content_sha256,
            content_type=meta.content_type,
            byte_size=meta.byte_size,
            storage_backend=meta.storage_backend,
        )
        db.add(obj)
        db.flush()

    rec = EvidenceRecord(
        tenant_id=tenant_id,
        business_id=business_id,
        evidence_object_id=obj.id,
        source_type="uploaded_file",
        source_ref=meta.object_key,
        content_sha256=meta.content_sha256,
        metadata_json={
            "content_type": meta.content_type,
            "byte_size": meta.byte_size,
            "storage_backend": meta.storage_backend,
        },
        evidence_type=evidence_type,
        source_name=(source_name or safe_name).strip(),
        original_filename=safe_name,
        uploaded_by_user_id=actor_user_id,
        last_checked_at=datetime.now(UTC),
        verification_status="unverified",
        expires_at=expires_at,
        notes=notes,
    )
    db.add(rec)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="evidence.uploaded",
        resource_type="evidence_record",
        resource_id=str(rec.id),
        details={
            "business_id": str(business_id),
            "filename": safe_name,
            "byte_size": meta.byte_size,
            "sha256": meta.content_sha256,
        },
    )
    return rec


def download_evidence_file(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    evidence_id: uuid.UUID,
    storage: ObjectStorage | None = None,
    settings: Settings | None = None,
) -> tuple[bytes, str, str]:
    """Return (bytes, content_type, safe_filename) for a tenant-owned uploaded evidence record."""
    set_tenant_rls_context(db, tenant_id)
    rec = db.scalar(
        select(EvidenceRecord).where(
            EvidenceRecord.tenant_id == tenant_id,
            EvidenceRecord.id == evidence_id,
        )
    )
    if rec is None or rec.evidence_object_id is None:
        raise EvidenceServiceError("Evidence file not found.")

    obj = db.scalar(
        select(EvidenceObject).where(
            EvidenceObject.tenant_id == tenant_id,
            EvidenceObject.id == rec.evidence_object_id,
        )
    )
    if obj is None:
        raise EvidenceServiceError("Stored evidence object metadata not found.")

    store = storage or create_object_storage(settings or get_settings())
    raw = store.get_object(tenant_id=tenant_id, object_key=obj.object_key)
    return raw, obj.content_type, rec.original_filename or "evidence.bin"


def list_business_evidence(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    verification_status: str | None = None,
    evidence_type: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[EvidenceRecord]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(EvidenceRecord).where(
        EvidenceRecord.tenant_id == tenant_id,
        EvidenceRecord.business_id == business_id,
    )
    if verification_status:
        stmt = stmt.where(EvidenceRecord.verification_status == verification_status)
    if evidence_type:
        stmt = stmt.where(EvidenceRecord.evidence_type == evidence_type)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            EvidenceRecord.source_name.ilike(pattern)
            | EvidenceRecord.source_ref.ilike(pattern)
            | EvidenceRecord.original_filename.ilike(pattern)
        )
    stmt = stmt.order_by(EvidenceRecord.collected_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def get_evidence_record(
    db: Session, *, tenant_id: uuid.UUID, evidence_id: uuid.UUID
) -> EvidenceRecord | None:
    set_tenant_rls_context(db, tenant_id)
    return db.scalar(
        select(EvidenceRecord).where(
            EvidenceRecord.tenant_id == tenant_id,
            EvidenceRecord.id == evidence_id,
        )
    )


def review_evidence(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    evidence_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    decision: str,
    notes: str,
) -> EvidenceRecord:
    """Explicit human review for an evidence record (requires `fact:verify`)."""
    set_tenant_rls_context(db, tenant_id)
    if decision not in VALID_EVIDENCE_REVIEW_STATUSES:
        raise EvidenceServiceError(f"Invalid review decision '{decision}'.")
    if not notes.strip():
        raise EvidenceServiceError("Review notes/reason are required.")

    rec = get_evidence_record(db, tenant_id=tenant_id, evidence_id=evidence_id)
    if rec is None:
        raise EvidenceServiceError("Evidence record not found.")

    rec.verification_status = decision
    rec.reviewed_by_user_id = reviewer_user_id
    rec.reviewed_at = datetime.now(UTC)
    rec.notes = notes.strip()
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=reviewer_user_id,
        event_type=f"evidence.{decision}",
        resource_type="evidence_record",
        resource_id=str(rec.id),
        details={"decision": decision, "notes": notes.strip()},
    )
    return rec
