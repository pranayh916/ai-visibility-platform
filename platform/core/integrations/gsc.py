"""Google Search Console OAuth2, property selection, and 90-day paginated sync (P1-01)."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from core.config import Settings
from core.entities.context import BusinessContext, load_business_context
from core.integrations.crypto import CredentialEncryptionError, decrypt_credentials, encrypt_credentials
from core.integrations.models import GscSearchMetric, IntegrationConnection
from core.logging import get_logger

logger = get_logger(__name__)

GSC_REQUIRED_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GSC_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
GSC_QUERY_URL_TEMPLATE = "https://www.googleapis.com/webmasters/v3/sites/{site_url}/searchAnalytics/query"


class GscIntegrationError(Exception):
    """Base error for Google Search Console integration."""


class GscAuthExpiredError(GscIntegrationError):
    """Raised when OAuth access/refresh token is expired or revoked."""


class GscQuotaError(GscIntegrationError):
    """Raised when GSC API returns HTTP 429 or quota exceeded."""


class GscPermissionError(GscIntegrationError):
    """Raised when GSC API returns HTTP 403 for property access."""


def _state_serializer(settings: Settings) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret_key.get_secret_value(), salt="gsc-oauth-state")


def create_gsc_oauth_state(
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    settings: Settings,
) -> str:
    payload = {
        "nonce": secrets.token_urlsafe(32),
        "tenant_id": str(tenant_id),
        "business_id": str(business_id),
        "user_id": str(user_id),
    }
    return str(_state_serializer(settings).dumps(payload))


def verify_gsc_oauth_state(token: str, settings: Settings, max_age_seconds: int = 900) -> dict[str, str]:
    try:
        data = _state_serializer(settings).loads(token, max_age=max_age_seconds)
        if (
            not isinstance(data, dict)
            or not {"tenant_id", "business_id", "user_id", "nonce"}.issubset(data)
            or not data.get("nonce")
        ):
            raise GscIntegrationError("Invalid OAuth state payload.")
        return {str(k): str(v) for k, v in data.items()}
    except (BadSignature, SignatureExpired) as exc:
        raise GscIntegrationError("OAuth state is invalid or expired.") from exc


def build_gsc_auth_url(
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, str]:
    if not settings.has_google_oauth_config():
        raise GscIntegrationError("Google OAuth client credentials are not configured.")
    state = create_gsc_oauth_state(
        tenant_id=tenant_id,
        business_id=business_id,
        user_id=user_id,
        settings=settings,
    )
    params = {
        "client_id": settings.google_oauth_client_id,
        "redirect_uri": settings.google_oauth_redirect_uri,
        "response_type": "code",
        "scope": " ".join(GSC_REQUIRED_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}", state


def _get_or_create_connection(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
) -> IntegrationConnection:
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant_id,
            IntegrationConnection.business_id == business_id,
            IntegrationConnection.kind == "gsc",
        )
    )
    if conn is None:
        conn = IntegrationConnection(
            tenant_id=tenant_id,
            business_id=business_id,
            kind="gsc",
            status="disconnected",
            scopes=list(GSC_REQUIRED_SCOPES),
        )
        db.add(conn)
        db.flush()
    return conn


def _property_host(property_uri: str) -> str | None:
    raw = property_uri.removeprefix("sc-domain:")
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    return parsed.hostname.lower() if parsed.hostname else None


def _mock_property_uri(context: BusinessContext) -> str | None:
    if not context.primary_website_url:
        return None
    parsed = urlsplit(context.primary_website_url)
    if not parsed.hostname:
        return None
    return f"{parsed.scheme.lower()}://{parsed.hostname.lower()}/"


def _mock_context_hash(context: BusinessContext, property_uri: str | None) -> str:
    payload = {
        "business_id": str(context.business_id),
        "profile_version": context.profile_version,
        "website": property_uri,
        "products": context.products,
        "services": context.services,
        "city": context.city,
        "state": context.state,
        "country": context.country,
        "target_audience": context.target_audience,
        "service_areas": context.service_areas,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def mock_context_is_current(db: Session, *, conn: IntegrationConnection) -> bool:
    if conn.auth_mode != "mock":
        return True
    context = load_business_context(
        db,
        tenant_id=conn.tenant_id,
        business_id=conn.business_id,
    )
    return (
        str(conn.sync_cursor.get("context_hash") or "")
        == _mock_context_hash(context, conn.selected_property_uri)
    )


def _mock_gsc_rows(context: BusinessContext, property_uri: str, end_date: date) -> list[dict[str, Any]]:
    offerings = list(context.services or context.products)
    if not offerings:
        return []

    location = context.location_display or (
        context.service_areas[0] if context.service_areas else None
    )
    primary = offerings[0]
    secondary = offerings[1] if len(offerings) > 1 else primary
    audience = f" for {context.target_audience}" if context.target_audience else ""
    location_phrase = f" in {location}" if location else ""
    query_specs = [
        f"{primary}{location_phrase}",
        f"best {context.trade_category} near {location}" if location else f"best {context.trade_category}",
        f"{context.name} {secondary}{audience}",
        f"how much does {primary} cost{location_phrase}",
        f"{context.name} contact information{location_phrase}",
    ]

    rows: list[dict[str, Any]] = []
    for index, query in enumerate(query_specs):
        metric_date = end_date - timedelta(days=index)
        seed = hashlib.sha256(
            f"{context.business_id}|{context.profile_version}|{query}".encode()
        ).digest()
        impressions = 120 + (seed[0] % 481)
        clicks = min(1 + (seed[1] % 46), impressions)
        ctr = clicks / impressions
        position = 1.2 + (seed[2] % 61) / 10
        rows.append(
            {
                "keys": [metric_date.isoformat(), query, property_uri],
                "clicks": clicks,
                "impressions": impressions,
                "ctr": ctr,
                "position": position,
            }
        )
    return rows


def connect_gsc_mock(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
) -> IntegrationConnection:
    """Connect GSC in explicit mock mode using only the selected business profile."""
    context = load_business_context(db, tenant_id=tenant_id, business_id=business_id)
    property_uri = _mock_property_uri(context)
    context_hash = _mock_context_hash(context, property_uri)
    conn = _get_or_create_connection(db, tenant_id=tenant_id, business_id=business_id)
    previous_hash = str(conn.sync_cursor.get("context_hash") or "")
    if conn.auth_mode != "mock" or previous_hash != context_hash:
        db.execute(
            delete(GscSearchMetric).where(
                GscSearchMetric.tenant_id == tenant_id,
                GscSearchMetric.connection_id == conn.id,
            )
        )
    conn.auth_mode = "mock"
    conn.status = "mock_connected"
    conn.scopes = list(GSC_REQUIRED_SCOPES)
    conn.available_properties = (
        [{"siteUrl": property_uri, "permissionLevel": "synthetic_mock"}]
        if property_uri
        else []
    )
    conn.selected_property_uri = property_uri
    conn.last_error = None
    conn.encrypted_credentials = None
    conn.sync_cursor = {
        "mode": "mock",
        "context_hash": context_hash,
        "property_uri": property_uri,
    }
    db.flush()
    logger.info("Connected GSC in explicit mock mode", extra={"event_type": "gsc.mock_connected"})
    return conn


def exchange_gsc_code(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    code: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> IntegrationConnection:
    """Exchange OAuth authorization code for tokens and store encrypted credentials."""
    if not settings.has_google_oauth_config():
        raise GscIntegrationError("Google OAuth client credentials are not configured.")

    conn = _get_or_create_connection(db, tenant_id=tenant_id, business_id=business_id)
    if conn.auth_mode == "mock":
        db.execute(
            delete(GscSearchMetric).where(
                GscSearchMetric.tenant_id == tenant_id,
                GscSearchMetric.connection_id == conn.id,
            )
        )
    conn.auth_mode = "oauth"
    conn.status = "disconnected"
    conn.available_properties = []
    conn.selected_property_uri = None
    conn.encrypted_credentials = None
    conn.last_error = None
    db.flush()

    payload = {
        "code": code,
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret.get_secret_value(),
        "redirect_uri": settings.google_oauth_redirect_uri,
        "grant_type": "authorization_code",
    }
    client = http_client or httpx.Client(timeout=15.0)
    close_client = http_client is None
    try:
        resp = client.post(GOOGLE_TOKEN_URL, data=payload)
        if resp.status_code != 200:
            raise GscIntegrationError(f"OAuth token exchange failed with HTTP {resp.status_code}.")
        try:
            token_data = resp.json()
        except ValueError as exc:
            raise GscIntegrationError("Google OAuth token exchange returned malformed JSON.") from exc
        if not token_data.get("access_token"):
            raise GscIntegrationError("Google OAuth token exchange did not return an access token.")
        granted_scopes = set(str(token_data.get("scope", "")).split())
        if granted_scopes and not set(GSC_REQUIRED_SCOPES).issubset(granted_scopes):
            raise GscPermissionError("Google authorization did not grant Search Console read-only access.")
        expires_in = int(token_data.get("expires_in", 3600))
        creds = {
            "access_token": token_data["access_token"],
            "refresh_token": token_data.get("refresh_token", ""),
            "expires_at": (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat(),
            "token_type": token_data.get("token_type", "Bearer"),
        }
        conn.auth_mode = "oauth"
        conn.status = "connected"
        conn.scopes = list(GSC_REQUIRED_SCOPES)
        conn.encrypted_credentials = encrypt_credentials(creds, settings)
        conn.last_error = None
        db.flush()

        # Fetch verified properties immediately
        list_gsc_properties(db, conn=conn, settings=settings, http_client=client)
        return conn
    except GscIntegrationError as exc:
        conn.status = "error"
        conn.last_error = str(exc)
        db.flush()
        raise
    except httpx.HTTPError as exc:
        conn.status = "error"
        conn.last_error = f"Network error during OAuth token exchange: {type(exc).__name__}"
        db.flush()
        raise GscIntegrationError(conn.last_error) from exc
    finally:
        if close_client:
            client.close()


def _ensure_valid_access_token(
    db: Session,
    *,
    conn: IntegrationConnection,
    settings: Settings,
    http_client: httpx.Client,
) -> str:
    if not conn.encrypted_credentials:
        conn.status = "expired"
        conn.last_error = "Missing stored OAuth credentials; reconnect required."
        db.flush()
        raise GscAuthExpiredError(conn.last_error)

    creds = decrypt_credentials(conn.encrypted_credentials, settings)
    expires_at_raw = creds.get("expires_at")
    expires_at = datetime.fromisoformat(str(expires_at_raw)) if expires_at_raw else datetime.now(UTC)
    if expires_at > datetime.now(UTC) + timedelta(seconds=60):
        return str(creds["access_token"])

    refresh_token = str(creds.get("refresh_token") or "")
    if not refresh_token:
        conn.status = "expired"
        conn.last_error = "OAuth access token expired and no refresh token is available; reconnect required."
        db.flush()
        raise GscAuthExpiredError(conn.last_error)

    try:
        resp = http_client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_oauth_client_id,
                "client_secret": settings.google_oauth_client_secret.get_secret_value(),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    except httpx.HTTPError as exc:
        conn.status = "error"
        conn.last_error = "Google OAuth token refresh could not reach Google; retry or reconnect."
        db.flush()
        raise GscIntegrationError(conn.last_error) from exc
    if resp.status_code in {400, 401}:
        conn.status = "expired"
        conn.last_error = "Google OAuth refresh token expired or revoked; reconnect required."
        db.flush()
        raise GscAuthExpiredError(conn.last_error)
    if resp.status_code != 200:
        conn.status = "error"
        conn.last_error = f"Token refresh failed with HTTP {resp.status_code}."
        db.flush()
        raise GscIntegrationError(conn.last_error)

    try:
        data = resp.json()
        if not data.get("access_token"):
            raise ValueError("missing access_token")
    except ValueError as exc:
        conn.status = "error"
        conn.last_error = "Google OAuth token refresh returned an invalid response."
        db.flush()
        raise GscIntegrationError(conn.last_error) from exc
    expires_in = int(data.get("expires_in", 3600))
    creds["access_token"] = data["access_token"]
    creds["expires_at"] = (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
    conn.encrypted_credentials = encrypt_credentials(creds, settings)
    conn.status = "connected"
    conn.last_error = None
    db.flush()
    return str(creds["access_token"])


def list_gsc_properties(
    db: Session,
    *,
    conn: IntegrationConnection,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> list[dict[str, str]]:
    if conn.auth_mode == "mock":
        return list(conn.available_properties)

    client = http_client or httpx.Client(timeout=15.0)
    close_client = http_client is None
    try:
        token = _ensure_valid_access_token(db, conn=conn, settings=settings, http_client=client)
        resp = client.get(GSC_SITES_URL, headers={"Authorization": f"Bearer {token}"})
        if resp.status_code == 401:
            conn.status = "expired"
            conn.last_error = "Google OAuth authorization expired; reconnect required."
            db.flush()
            raise GscAuthExpiredError(conn.last_error)
        if resp.status_code == 403:
            raise GscPermissionError("Insufficient permissions to list Search Console sites.")
        if resp.status_code == 429:
            raise GscQuotaError("Google Search Console API quota exceeded.")
        if resp.status_code != 200:
            raise GscIntegrationError(f"GSC sites API returned HTTP {resp.status_code}.")

        try:
            response_data = resp.json()
        except ValueError as exc:
            raise GscIntegrationError("GSC sites API returned malformed JSON.") from exc
        entries = [
            {
                "siteUrl": str(item["siteUrl"]),
                "permissionLevel": str(item.get("permissionLevel", "unknown")),
            }
            for item in response_data.get("siteEntry", [])
        ]
        conn.available_properties = entries
        if conn.selected_property_uri not in {entry["siteUrl"] for entry in entries}:
            conn.selected_property_uri = None
        db.flush()
        return entries
    except httpx.HTTPError as exc:
        conn.status = "error"
        conn.last_error = f"Network error retrieving Search Console properties: {type(exc).__name__}."
        db.flush()
        raise GscIntegrationError(conn.last_error) from exc
    finally:
        if close_client:
            client.close()


def disconnect_gsc(
    db: Session,
    *,
    conn: IntegrationConnection,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> IntegrationConnection:
    """Revoke an OAuth token when possible and always remove local credentials."""
    revoke_warning: str | None = None
    if conn.auth_mode == "oauth" and conn.encrypted_credentials:
        client = http_client or httpx.Client(timeout=15.0)
        close_client = http_client is None
        try:
            creds = decrypt_credentials(conn.encrypted_credentials, settings)
            token = str(creds.get("refresh_token") or creds.get("access_token") or "")
            if token:
                response = client.post(GOOGLE_REVOKE_URL, data={"token": token})
                if response.status_code not in {200, 400}:
                    revoke_warning = "Local credentials were removed, but Google token revocation could not be confirmed."
        except (CredentialEncryptionError, httpx.HTTPError):
            revoke_warning = "Local credentials were removed, but Google token revocation could not be confirmed."
        finally:
            if close_client:
                client.close()

    conn.status = "disconnected"
    conn.encrypted_credentials = None
    conn.available_properties = []
    conn.selected_property_uri = None
    conn.scopes = []
    conn.last_error = revoke_warning
    conn.sync_cursor = {"mode": conn.auth_mode, "disconnected_at": datetime.now(UTC).isoformat()}
    db.flush()
    return conn


def select_gsc_property(
    db: Session,
    *,
    conn: IntegrationConnection,
    property_uri: str,
) -> IntegrationConnection:
    allowed = {p.get("siteUrl") for p in conn.available_properties}
    if allowed and property_uri not in allowed:
        raise GscPermissionError(f"Property '{property_uri}' is not in verified Search Console sites.")
    context = load_business_context(
        db,
        tenant_id=conn.tenant_id,
        business_id=conn.business_id,
    )
    property_host = _property_host(property_uri)
    website_host = _property_host(context.primary_website_url or "")
    if not property_host or not website_host or property_host != website_host:
        raise GscPermissionError(
            "Selected Search Console property does not match the business website."
        )
    conn.selected_property_uri = property_uri
    db.flush()
    return conn


def _compute_row_hash(property_uri: str, metric_date: date, query: str, landing_page: str) -> str:
    raw = f"{property_uri}|{metric_date.isoformat()}|{query}|{landing_page}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _upsert_gsc_rows(
    db: Session,
    *,
    conn: IntegrationConnection,
    property_uri: str,
    rows: list[dict[str, Any]],
    completeness: str,
) -> int:
    upserted = 0
    for item in rows:
        keys = item.get("keys", [])
        if len(keys) < 3:
            continue
        metric_date = date.fromisoformat(str(keys[0]))
        query = str(keys[1])[:1024]
        landing_page = str(keys[2])[:2048]
        row_hash = _compute_row_hash(property_uri, metric_date, query, landing_page)
        existing = db.scalar(
            select(GscSearchMetric).where(
                GscSearchMetric.tenant_id == conn.tenant_id,
                GscSearchMetric.connection_id == conn.id,
                GscSearchMetric.row_hash == row_hash,
            )
        )
        if existing is None:
            existing = GscSearchMetric(
                tenant_id=conn.tenant_id,
                connection_id=conn.id,
                business_id=conn.business_id,
                property_uri=property_uri,
                metric_date=metric_date,
                query=query,
                landing_page=landing_page,
                row_hash=row_hash,
                clicks=int(item.get("clicks", 0)),
                impressions=int(item.get("impressions", 0)),
                ctr=float(item.get("ctr", 0.0)),
                position=float(item.get("position", 0.0)),
                data_completeness=completeness,
            )
            db.add(existing)
        else:
            existing.clicks = int(item.get("clicks", 0))
            existing.impressions = int(item.get("impressions", 0))
            existing.ctr = float(item.get("ctr", 0.0))
            existing.position = float(item.get("position", 0.0))
            existing.data_completeness = completeness
            existing.collected_at = datetime.now(UTC)
        upserted += 1
    return upserted


def sync_gsc_90_days(
    db: Session,
    *,
    conn: IntegrationConnection,
    settings: Settings,
    http_client: httpx.Client | None = None,
    row_limit: int = 25000,
) -> dict[str, Any]:
    """Fetch last 90 days of GSC Search Analytics with pagination and completeness tracking."""
    if not conn.selected_property_uri:
        raise GscIntegrationError("No Search Console property selected.")

    end_date = datetime.now(UTC).date()
    start_date = end_date - timedelta(days=90)
    property_uri = conn.selected_property_uri

    if conn.auth_mode == "mock":
        context = load_business_context(
            db,
            tenant_id=conn.tenant_id,
            business_id=conn.business_id,
        )
        context_hash = _mock_context_hash(context, property_uri)
        if conn.sync_cursor.get("context_hash") != context_hash:
            db.execute(
                delete(GscSearchMetric).where(
                    GscSearchMetric.tenant_id == conn.tenant_id,
                    GscSearchMetric.connection_id == conn.id,
                )
            )
        rows = _mock_gsc_rows(context, property_uri, end_date)
        count = _upsert_gsc_rows(
            db,
            conn=conn,
            property_uri=property_uri,
            rows=rows,
            completeness="complete" if rows else "unavailable",
        )
        conn.last_synced_at = datetime.now(UTC)
        conn.data_completeness = "complete" if rows else "unavailable"
        warning = (
            None
            if rows
            else "Add at least one product or service before generating mock GSC queries."
        )
        conn.sync_cursor = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "start_row": 0,
            "pages_fetched": 1,
            "rows_ingested": count,
            "mode": "mock",
            "context_hash": context_hash,
            "source": "synthetic_business_profile",
            "warning": warning,
        }
        conn.last_error = warning
        db.flush()
        return dict(conn.sync_cursor)

    client = http_client or httpx.Client(timeout=30.0)
    close_client = http_client is None
    start_row = 0
    pages_fetched = 0
    total_ingested = 0
    completeness = "complete"
    encoded_site = quote(property_uri, safe="")
    url = GSC_QUERY_URL_TEMPLATE.format(site_url=encoded_site)

    try:
        token = _ensure_valid_access_token(db, conn=conn, settings=settings, http_client=client)
        while True:
            body = {
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
                "dimensions": ["date", "query", "page"],
                "rowLimit": row_limit,
                "startRow": start_row,
            }
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
            if resp.status_code == 401:
                conn.status = "expired"
                conn.last_error = "Google OAuth token expired during sync; reconnect required."
                db.flush()
                raise GscAuthExpiredError(conn.last_error)
            if resp.status_code == 403:
                conn.status = "error"
                conn.last_error = "Permission denied for selected Search Console property."
                db.flush()
                raise GscPermissionError(conn.last_error)
            if resp.status_code == 429:
                completeness = "partial"
                conn.last_error = "GSC API quota exceeded during pagination; partial data saved."
                break
            if resp.status_code != 200:
                conn.status = "error"
                conn.last_error = f"GSC Search Analytics API returned HTTP {resp.status_code}."
                db.flush()
                raise GscIntegrationError(conn.last_error)

            rows = resp.json().get("rows", [])
            pages_fetched += 1
            total_ingested += _upsert_gsc_rows(
                db,
                conn=conn,
                property_uri=property_uri,
                rows=rows,
                completeness=completeness,
            )
            if len(rows) < row_limit:
                break
            start_row += row_limit

        conn.last_synced_at = datetime.now(UTC)
        conn.data_completeness = completeness
        conn.sync_cursor = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "next_start_row": start_row + (row_limit if completeness == "partial" else 0),
            "pages_fetched": pages_fetched,
            "rows_ingested": total_ingested,
            "mode": "oauth",
        }
        if completeness == "complete":
            conn.last_error = None
        db.flush()
        return dict(conn.sync_cursor)
    except httpx.HTTPError as exc:
        conn.status = "error"
        conn.data_completeness = "partial" if total_ingested > 0 else "unavailable"
        conn.last_error = f"Network error during GSC sync: {type(exc).__name__}"
        db.flush()
        raise GscIntegrationError(conn.last_error) from exc
    finally:
        if close_client:
            client.close()
