"""Pydantic v2 API request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str


class ReadinessCheck(BaseModel):
    status: Literal["ok", "unavailable", "not_configured"]
    detail: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, ReadinessCheck]


class AuthLoginResponse(BaseModel):
    authorization_url: str
    state: str
    auth_mode: Literal["oidc", "local_dev_adapter"]


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    auth_mode: str


class TenantSummary(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    status: str
    role: str
    created_at: datetime


class AuthMeResponse(BaseModel):
    user: UserResponse
    tenants: list[TenantSummary]


class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    slug: str | None = Field(default=None, max_length=120)


class TenantMemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    status: str


class BusinessCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    trade_category: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    primary_website_url: str | None = Field(default=None, max_length=2048)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=100)
    branches: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)
    target_audience: str | None = Field(default=None, max_length=255)
    service_areas: list[str] = Field(default_factory=list)


class BusinessUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    trade_category: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    primary_website_url: str | None = Field(default=None, max_length=2048)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=100)
    branches: list[str] | None = None
    products: list[str] | None = None
    services: list[str] | None = None
    target_audience: str | None = Field(default=None, max_length=255)
    service_areas: list[str] | None = None
    status: Literal["active", "archived"] | None = None


class BusinessResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    trade_category: str
    description: str | None = None
    primary_website_url: str | None
    city: str | None
    state: str | None
    country: str | None = None
    branches: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)
    target_audience: str | None = None
    service_areas: list[str] = Field(default_factory=list)
    profile_version: int = 1
    status: str
    created_at: datetime
    updated_at: datetime


class IntegrationStatusItem(BaseModel):
    name: str
    configured: bool
    status: Literal["connected", "configured_unverified", "not_configured", "unavailable"]
    detail: str


class IntegrationsStatusResponse(BaseModel):
    items: list[IntegrationStatusItem]


class JobRunResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    workflow_id: str | None
    job_type: str
    status: str
    retry_count: int
    started_at: datetime | None
    completed_at: datetime | None
    error_details: str | None
    correlation_id: str | None
    result_summary: dict[str, object] | None
    created_at: datetime
