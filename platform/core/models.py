"""Imports all ORM models so SQLAlchemy metadata and Alembic see the full schema."""

from core.entities.models import Business, BusinessLocation, BusinessWebsite
from core.evidence.models import EvidenceObject, EvidenceRecord
from core.facts.models import Fact, FactSource
from core.identity.models import (
    AuditEvent,
    IdempotencyKey,
    Membership,
    Permission,
    Role,
    RolePermission,
    Tenant,
    User,
)
from core.metering.models import CostRecord, JobRun, OutboxEvent

TENANT_SCOPED_TABLES: tuple[str, ...] = (
    "memberships",
    "audit_events",
    "idempotency_keys",
    "businesses",
    "business_locations",
    "business_websites",
    "evidence_objects",
    "evidence_records",
    "facts",
    "fact_sources",
    "outbox_events",
    "job_runs",
    "cost_records",
)

__all__ = [
    "AuditEvent",
    "Business",
    "BusinessLocation",
    "BusinessWebsite",
    "CostRecord",
    "EvidenceObject",
    "EvidenceRecord",
    "Fact",
    "FactSource",
    "IdempotencyKey",
    "JobRun",
    "Membership",
    "OutboxEvent",
    "Permission",
    "Role",
    "RolePermission",
    "TENANT_SCOPED_TABLES",
    "Tenant",
    "User",
]
