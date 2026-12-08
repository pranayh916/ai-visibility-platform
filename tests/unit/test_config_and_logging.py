"""Unit tests for configuration guards, secret redaction in logs, and RBAC matrix."""

from __future__ import annotations

import json
import logging

import pytest
from pydantic import ValidationError

from core.config import Settings
from core.identity.rbac import PermissionCode, RoleName, has_permission
from core.logging import StructuredJsonFormatter, redact_sensitive


def test_production_forbids_disabled_oidc() -> None:
    with pytest.raises(ValidationError, match="OIDC_ENABLED must be true"):
        Settings(app_env="production", oidc_enabled=False)


def test_staging_requires_oidc_issuer_and_client() -> None:
    with pytest.raises(ValidationError, match="OIDC_ISSUER_URL"):
        Settings(app_env="staging", oidc_enabled=True, oidc_issuer_url="", oidc_client_id="")


def test_redact_sensitive_removes_secrets() -> None:
    raw = {
        "tenant_id": "t-123",
        "openai_api_key": "sk-secret-value",
        "nested": {"access_token": "tok-xyz", "safe_field": "ok"},
    }
    clean = redact_sensitive(raw)
    assert clean["tenant_id"] == "t-123"
    assert clean["openai_api_key"] == "[REDACTED]"
    assert clean["nested"]["access_token"] == "[REDACTED]"
    assert clean["nested"]["safe_field"] == "ok"


def test_structured_json_formatter_outputs_correlation_fields() -> None:
    formatter = StructuredJsonFormatter(service_name="test-svc")
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Audit event",
        args=(),
        exc_info=None,
    )
    record.extra_data = {"api_key": "secret123", "business": "Dayton HVAC"}  # type: ignore[attr-defined]
    parsed = json.loads(formatter.format(record))
    assert parsed["service"] == "test-svc"
    assert parsed["data"]["api_key"] == "[REDACTED]"
    assert parsed["data"]["business"] == "Dayton HVAC"


def test_rbac_permission_matrix() -> None:
    assert has_permission(RoleName.OWNER, PermissionCode.TENANT_MANAGE) is True
    assert has_permission(RoleName.ADMIN, PermissionCode.BUSINESS_WRITE) is True
    assert has_permission(RoleName.MEMBER, PermissionCode.BUSINESS_WRITE) is True
    assert has_permission(RoleName.MEMBER, PermissionCode.TENANT_MANAGE) is False
    assert has_permission(RoleName.VIEWER, PermissionCode.BUSINESS_READ) is True
    assert has_permission(RoleName.VIEWER, PermissionCode.BUSINESS_WRITE) is False
