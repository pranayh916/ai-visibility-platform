"""Centralized Role-Based Access Control (RBAC) definitions (P0-03)."""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class PermissionCode(StrEnum):
    TENANT_READ = "tenant:read"
    TENANT_MANAGE = "tenant:manage"
    BUSINESS_READ = "business:read"
    BUSINESS_WRITE = "business:write"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_WRITE = "evidence:write"
    JOB_READ = "job:read"
    JOB_WRITE = "job:write"
    INTEGRATION_READ = "integration:read"
    INTEGRATION_WRITE = "integration:write"
    FACT_READ = "fact:read"
    FACT_WRITE = "fact:write"
    FACT_VERIFY = "fact:verify"
    CHANGE_APPROVE = "change:approve"


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    RoleName.OWNER: frozenset(p.value for p in PermissionCode),
    RoleName.ADMIN: frozenset(p.value for p in PermissionCode),
    RoleName.MEMBER: frozenset(
        {
            PermissionCode.TENANT_READ.value,
            PermissionCode.BUSINESS_READ.value,
            PermissionCode.BUSINESS_WRITE.value,
            PermissionCode.EVIDENCE_READ.value,
            PermissionCode.EVIDENCE_WRITE.value,
            PermissionCode.JOB_READ.value,
            PermissionCode.JOB_WRITE.value,
            PermissionCode.INTEGRATION_READ.value,
            PermissionCode.INTEGRATION_WRITE.value,
            PermissionCode.FACT_READ.value,
            PermissionCode.FACT_WRITE.value,
        }
    ),
    RoleName.VIEWER: frozenset(
        {
            PermissionCode.TENANT_READ.value,
            PermissionCode.BUSINESS_READ.value,
            PermissionCode.EVIDENCE_READ.value,
            PermissionCode.JOB_READ.value,
            PermissionCode.INTEGRATION_READ.value,
            PermissionCode.FACT_READ.value,
        }
    ),
}


def has_permission(role_name: str, permission: str | PermissionCode) -> bool:
    code = permission.value if isinstance(permission, PermissionCode) else permission
    return code in ROLE_PERMISSIONS.get(role_name, frozenset())
