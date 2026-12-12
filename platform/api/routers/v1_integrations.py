"""Phase 1 Milestone A API router (/v1) for GSC, RE2 labels, and AI clicks ingestion."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.config import Settings, get_settings
from core.db import get_db, set_tenant_rls_context
from core.entities.models import Business
from core.identity.rbac import PermissionCode
from core.identity.service import record_audit_event
from core.integrations.ai_clicks import (
    CsvIngestionError,
    DuplicateImportError,
    ingest_ai_clicks_csv,
)
from core.integrations.gsc import (
    GscAuthExpiredError,
    GscIntegrationError,
    GscPermissionError,
    GscQuotaError,
    build_gsc_auth_url,
    connect_gsc_mock,
    disconnect_gsc,
    exchange_gsc_code,
    mock_context_is_current,
    select_gsc_property,
    sync_gsc_90_days,
    verify_gsc_oauth_state,
)
from core.integrations.models import (
    AiClickImport,
    AiClickRow,
    GscSearchMetric,
    IntegrationConnection,
    QueryClassification,
)
from core.integrations.re2_labels import (
    UnsafeRegexError,
    classify_and_store_queries,
    review_query_classification,
)

router = APIRouter(prefix="/v1", tags=["phase1-integrations"])


# --- Schemas ---


class ConnectIntegrationRequest(BaseModel):
    business_id: uuid.UUID
    mode: Literal["auto", "oauth", "mock"] = "auto"


class IntegrationConnectionResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    kind: str
    status: str
    auth_mode: str
    scopes: list[str]
    selected_property_uri: str | None
    available_properties: list[dict[str, str]]
    last_synced_at: datetime | None
    sync_cursor: dict[str, Any]
    data_completeness: str
    last_error: str | None


class ConnectIntegrationResponse(BaseModel):
    kind: str
    mode: str
    auth_url: str | None = None
    connection: IntegrationConnectionResponse | None = None


class SelectPropertyRequest(BaseModel):
    property_uri: str = Field(min_length=1, max_length=1024)


class GscMetricRowResponse(BaseModel):
    id: uuid.UUID
    metric_date: date
    query: str
    landing_page: str
    clicks: int
    impressions: int
    ctr: float
    position: float
    data_completeness: str


class GscMetricsSummaryResponse(BaseModel):
    connection_id: uuid.UUID
    property_uri: str | None
    auth_mode: str
    source_label: str
    data_completeness: str
    total_clicks: int
    total_impressions: int
    row_count: int
    empty_state_message: str | None = None
    rows: list[GscMetricRowResponse]


class ClassifyQueriesRequest(BaseModel):
    business_id: uuid.UUID
    queries: list[str] = Field(min_length=1, max_length=500)
    excluding_regex: str | None = None
    rule_version: str = "re2_v1"


class QueryClassificationResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    query_text: str
    labels: list[str]
    excluded_by_brand: bool
    rule_version: str
    review_status: str
    reviewed_at: datetime | None


class ReviewClassificationRequest(BaseModel):
    labels: list[str]
    excluded_by_brand: bool = False


class AiClicksCsvImportRequest(BaseModel):
    business_id: uuid.UUID
    filename: str = Field(min_length=1, max_length=255)
    csv_content: str = Field(min_length=1)
    import_version: str = Field(default="v1", min_length=1, max_length=32)
    column_mapping: dict[str, str]


class AiClickRowResponse(BaseModel):
    id: uuid.UUID
    query_group: str
    provider: str | None
    metric_date: date | None
    ai_clicks: int | None
    ai_clicks_state: str
    impressions: int | None
    impressions_state: str


class AiClickImportResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    source_type: str
    import_version: str
    filename: str
    content_sha256: str
    row_count: int
    status: str
    created_at: datetime
    rows: list[AiClickRowResponse] = Field(default_factory=list)


def _to_conn_response(conn: IntegrationConnection) -> IntegrationConnectionResponse:
    return IntegrationConnectionResponse(
        id=conn.id,
        tenant_id=conn.tenant_id,
        business_id=conn.business_id,
        kind=conn.kind,
        status=conn.status,
        auth_mode=conn.auth_mode,
        scopes=list(conn.scopes),
        selected_property_uri=conn.selected_property_uri,
        available_properties=list(conn.available_properties),
        last_synced_at=conn.last_synced_at,
        sync_cursor=dict(conn.sync_cursor),
        data_completeness=conn.data_completeness,
        last_error=conn.last_error,
    )


def _require_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> Business:
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return biz


# --- P1-01: Google Search Console ---


@router.post("/integrations/{kind}/connect", response_model=ConnectIntegrationResponse)
def connect_integration(
    kind: str,
    body: ConnectIntegrationRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConnectIntegrationResponse:
    if kind.lower() != "gsc":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported integration kind '{kind}'. Supported: gsc.",
        )
    _require_business(db, ctx.tenant_id, body.business_id)

    use_oauth = body.mode == "oauth" or body.mode == "auto"
    if body.mode == "auto" and not settings.has_google_oauth_config():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google OAuth is not configured. Explicitly select mock mode for synthetic test data.",
        )
    if use_oauth:
        if not settings.has_google_oauth_config():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Google OAuth is not configured. Select mock mode explicitly.",
            )
        try:
            auth_url, _state = build_gsc_auth_url(
                tenant_id=ctx.tenant_id,
                business_id=body.business_id,
                user_id=ctx.user.id,
                settings=settings,
            )
            return ConnectIntegrationResponse(kind="gsc", mode="oauth", auth_url=auth_url)
        except GscIntegrationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    conn = connect_gsc_mock(db, tenant_id=ctx.tenant_id, business_id=body.business_id)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        event_type="integration.gsc_mock_connected",
        resource_type="integration_connection",
        resource_id=str(conn.id),
    )
    db.commit()
    return ConnectIntegrationResponse(
        kind="gsc",
        mode="mock",
        connection=_to_conn_response(conn),
    )


@router.get("/integrations/gsc/callback", response_model=None)
def gsc_oauth_callback(
    code: str | None = Query(default=None, min_length=1),
    state: str = Query(..., min_length=1),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    try:
        state_data = verify_gsc_oauth_state(state, settings)
        tid = uuid.UUID(state_data["tenant_id"])
        bid = uuid.UUID(state_data["business_id"])
        uid = uuid.UUID(state_data["user_id"])
        frontend = settings.frontend_base_url.rstrip("/")
        if error:
            callback_status = "cancelled" if error == "access_denied" else "error"
            return RedirectResponse(
                f"{frontend}/integrations?{urlencode({'gsc_status': callback_status, 'business_id': bid})}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
        if not code:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google callback did not include an authorization code.")
        set_tenant_rls_context(db, tid)
        conn = exchange_gsc_code(
            db,
            tenant_id=tid,
            business_id=bid,
            code=code,
            settings=settings,
        )
        record_audit_event(
            db,
            tenant_id=tid,
            actor_user_id=uid,
            event_type="integration.gsc_oauth_connected",
            resource_type="integration_connection",
            resource_id=str(conn.id),
        )
        db.commit()
        return RedirectResponse(
            f"{frontend}/integrations?{urlencode({'gsc_status': 'connected', 'business_id': bid})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except GscIntegrationError as exc:
        if "state_data" in locals():
            return RedirectResponse(
                f"{settings.frontend_base_url.rstrip('/')}/integrations?"
                f"{urlencode({'gsc_status': 'error', 'business_id': state_data.get('business_id', ''), 'gsc_error': str(exc)})}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/integrations/gsc/connections", response_model=list[IntegrationConnectionResponse])
def list_gsc_connections(
    business_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_READ)),
    db: Session = Depends(get_db),
) -> list[IntegrationConnectionResponse]:
    stmt = select(IntegrationConnection).where(
        IntegrationConnection.tenant_id == ctx.tenant_id,
        IntegrationConnection.kind == "gsc",
    )
    if business_id is not None:
        stmt = stmt.where(IntegrationConnection.business_id == business_id)
    conns = list(db.scalars(stmt.order_by(IntegrationConnection.created_at.desc())).all())
    return [_to_conn_response(c) for c in conns]


@router.post("/integrations/gsc/{connection_id}/disconnect", response_model=IntegrationConnectionResponse)
def disconnect_gsc_connection(
    connection_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IntegrationConnectionResponse:
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == ctx.tenant_id,
            IntegrationConnection.id == connection_id,
        )
    )
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSC connection not found.")
    disconnect_gsc(db, conn=conn, settings=settings)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        event_type="integration.gsc_disconnected",
        resource_type="integration_connection",
        resource_id=str(conn.id),
    )
    db.commit()
    return _to_conn_response(conn)


@router.post("/integrations/gsc/{connection_id}/property", response_model=IntegrationConnectionResponse)
def set_gsc_property(
    connection_id: uuid.UUID,
    body: SelectPropertyRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
) -> IntegrationConnectionResponse:
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == ctx.tenant_id,
            IntegrationConnection.id == connection_id,
        )
    )
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSC connection not found.")
    try:
        select_gsc_property(db, conn=conn, property_uri=body.property_uri)
        db.commit()
        return _to_conn_response(conn)
    except GscPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/integrations/gsc/{connection_id}/sync", response_model=IntegrationConnectionResponse)
def trigger_gsc_sync(
    connection_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IntegrationConnectionResponse:
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == ctx.tenant_id,
            IntegrationConnection.id == connection_id,
        )
    )
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSC connection not found.")
    try:
        sync_gsc_90_days(db, conn=conn, settings=settings)
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="integration.gsc_synced",
            resource_type="integration_connection",
            resource_id=str(conn.id),
        )
        db.commit()
        return _to_conn_response(conn)
    except GscAuthExpiredError as exc:
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except GscPermissionError as exc:
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except GscQuotaError as exc:
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except GscIntegrationError as exc:
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/integrations/gsc/{connection_id}/metrics", response_model=GscMetricsSummaryResponse)
def get_gsc_metrics(
    connection_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_READ)),
    db: Session = Depends(get_db),
) -> GscMetricsSummaryResponse:
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == ctx.tenant_id,
            IntegrationConnection.id == connection_id,
        )
    )
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GSC connection not found.")

    stale_mock = conn.auth_mode == "mock" and not mock_context_is_current(db, conn=conn)
    rows = (
        []
        if stale_mock
        else list(
            db.scalars(
                select(GscSearchMetric)
                .where(
                    GscSearchMetric.tenant_id == ctx.tenant_id,
                    GscSearchMetric.connection_id == conn.id,
                )
                .order_by(GscSearchMetric.clicks.desc(), GscSearchMetric.impressions.desc())
                .limit(limit)
            ).all()
        )
    )
    return GscMetricsSummaryResponse(
        connection_id=conn.id,
        property_uri=conn.selected_property_uri,
        auth_mode=conn.auth_mode,
        source_label="MOCK DATA" if conn.auth_mode == "mock" else "LIVE DATA",
        data_completeness=conn.data_completeness,
        total_clicks=sum(r.clicks for r in rows),
        total_impressions=sum(r.impressions for r in rows),
        row_count=len(rows),
        empty_state_message=(
            "Stored mock data is stale for the current business profile. Run a fresh mock sync."
            if stale_mock
            else None
        ),
        rows=[
            GscMetricRowResponse(
                id=r.id,
                metric_date=r.metric_date,
                query=r.query,
                landing_page=r.landing_page,
                clicks=r.clicks,
                impressions=r.impressions,
                ctr=r.ctr,
                position=r.position,
                data_completeness=r.data_completeness,
            )
            for r in rows
        ],
    )


# --- P1-02: RE2 Query Label Library ---


@router.post("/labels/classify", response_model=list[QueryClassificationResponse])
def classify_queries(
    body: ClassifyQueriesRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
) -> list[QueryClassificationResponse]:
    _require_business(db, ctx.tenant_id, body.business_id)
    try:
        rows = classify_and_store_queries(
            db,
            tenant_id=ctx.tenant_id,
            business_id=body.business_id,
            queries=body.queries,
            excluding_regex=body.excluding_regex,
            rule_version=body.rule_version,
        )
        db.commit()
    except UnsafeRegexError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return [
        QueryClassificationResponse(
            id=r.id,
            business_id=r.business_id,
            query_text=r.query_text,
            labels=list(r.labels),
            excluded_by_brand=r.excluded_by_brand,
            rule_version=r.rule_version,
            review_status=r.review_status,
            reviewed_at=r.reviewed_at,
        )
        for r in rows
    ]


@router.get("/labels/classifications", response_model=list[QueryClassificationResponse])
def list_classifications(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_READ)),
    db: Session = Depends(get_db),
) -> list[QueryClassificationResponse]:
    rows = list(
        db.scalars(
            select(QueryClassification)
            .where(
                QueryClassification.tenant_id == ctx.tenant_id,
                QueryClassification.business_id == business_id,
            )
            .order_by(QueryClassification.created_at.desc())
        ).all()
    )
    return [
        QueryClassificationResponse(
            id=r.id,
            business_id=r.business_id,
            query_text=r.query_text,
            labels=list(r.labels),
            excluded_by_brand=r.excluded_by_brand,
            rule_version=r.rule_version,
            review_status=r.review_status,
            reviewed_at=r.reviewed_at,
        )
        for r in rows
    ]


@router.patch("/labels/classifications/{classification_id}", response_model=QueryClassificationResponse)
def update_classification_review(
    classification_id: uuid.UUID,
    body: ReviewClassificationRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
) -> QueryClassificationResponse:
    try:
        row = review_query_classification(
            db,
            tenant_id=ctx.tenant_id,
            classification_id=classification_id,
            reviewer_user_id=ctx.user.id,
            labels=body.labels,
            excluded_by_brand=body.excluded_by_brand,
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return QueryClassificationResponse(
        id=row.id,
        business_id=row.business_id,
        query_text=row.query_text,
        labels=list(row.labels),
        excluded_by_brand=row.excluded_by_brand,
        rule_version=row.rule_version,
        review_status=row.review_status,
        reviewed_at=row.reviewed_at,
    )


# --- P1-03: AI Clicks & Query Group CSV Ingestion ---


@router.post("/ai-clicks/import", response_model=AiClickImportResponse, status_code=status.HTTP_201_CREATED)
def import_ai_clicks_csv_endpoint(
    body: AiClicksCsvImportRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AiClickImportResponse:
    _require_business(db, ctx.tenant_id, body.business_id)
    try:
        batch = ingest_ai_clicks_csv(
            db,
            tenant_id=ctx.tenant_id,
            business_id=body.business_id,
            filename=body.filename,
            csv_bytes=body.csv_content.encode("utf-8"),
            column_mapping=body.column_mapping,
            import_version=body.import_version,
            settings=settings,
        )
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="ai_clicks.csv_imported",
            resource_type="ai_click_import",
            resource_id=str(batch.id),
        )
        db.commit()
    except DuplicateImportError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CsvIngestionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    rows = list(
        db.scalars(
            select(AiClickRow).where(
                AiClickRow.tenant_id == ctx.tenant_id,
                AiClickRow.import_id == batch.id,
            )
        ).all()
    )
    return AiClickImportResponse(
        id=batch.id,
        business_id=batch.business_id,
        source_type=batch.source_type,
        import_version=batch.import_version,
        filename=batch.filename,
        content_sha256=batch.content_sha256,
        row_count=batch.row_count,
        status=batch.status,
        created_at=batch.created_at,
        rows=[
            AiClickRowResponse(
                id=r.id,
                query_group=r.query_group,
                provider=r.provider,
                metric_date=r.metric_date,
                ai_clicks=r.ai_clicks,
                ai_clicks_state=r.ai_clicks_state,
                impressions=r.impressions,
                impressions_state=r.impressions_state,
            )
            for r in rows
        ],
    )


@router.get("/ai-clicks/imports", response_model=list[AiClickImportResponse])
def list_ai_click_imports(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_READ)),
    db: Session = Depends(get_db),
) -> list[AiClickImportResponse]:
    batches = list(
        db.scalars(
            select(AiClickImport)
            .where(
                AiClickImport.tenant_id == ctx.tenant_id,
                AiClickImport.business_id == business_id,
            )
            .order_by(AiClickImport.created_at.desc())
        ).all()
    )
    out: list[AiClickImportResponse] = []
    for batch in batches:
        rows = list(
            db.scalars(
                select(AiClickRow).where(
                    AiClickRow.tenant_id == ctx.tenant_id,
                    AiClickRow.import_id == batch.id,
                )
            ).all()
        )
        out.append(
            AiClickImportResponse(
                id=batch.id,
                business_id=batch.business_id,
                source_type=batch.source_type,
                import_version=batch.import_version,
                filename=batch.filename,
                content_sha256=batch.content_sha256,
                row_count=batch.row_count,
                status=batch.status,
                created_at=batch.created_at,
                rows=[
                    AiClickRowResponse(
                        id=r.id,
                        query_group=r.query_group,
                        provider=r.provider,
                        metric_date=r.metric_date,
                        ai_clicks=r.ai_clicks,
                        ai_clicks_state=r.ai_clicks_state,
                        impressions=r.impressions,
                        impressions_state=r.impressions_state,
                    )
                    for r in rows
                ],
            )
        )
    return out
