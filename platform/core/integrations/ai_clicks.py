"""AI clicks & AI query group CSV/API ingestion with explicit state preservation (P1-03)."""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import Settings
from core.evidence.models import EvidenceObject
from core.evidence.storage import create_object_storage
from core.integrations.models import AiClickImport, AiClickRow

MetricValueState = Literal["present", "missing", "unavailable", "suppressed"]

_SUPPRESSED_TOKENS = {"suppressed", "<suppressed>", "redacted", "privacy_suppressed", "*"}
_UNAVAILABLE_TOKENS = {"unavailable", "n/a", "na", "not_available", "none", "null", "-"}


class CsvIngestionError(ValueError):
    """Raised when an AI clicks CSV fails validation or is a duplicate import."""


class DuplicateImportError(CsvIngestionError):
    """Raised when the same CSV content + import_version was already imported."""


def parse_metric_cell(raw_value: str | None) -> tuple[int | None, MetricValueState]:
    """Parse an integer metric cell without ever converting missing/suppressed to 0."""
    if raw_value is None:
        return None, "missing"
    cleaned = raw_value.strip()
    if cleaned == "":
        return None, "missing"
    lowered = cleaned.lower()
    if lowered in _SUPPRESSED_TOKENS:
        return None, "suppressed"
    if lowered in _UNAVAILABLE_TOKENS:
        return None, "unavailable"
    try:
        parsed = int(cleaned)
    except ValueError as exc:
        raise CsvIngestionError(f"Invalid integer metric value: '{cleaned}'.") from exc
    if parsed < 0:
        raise CsvIngestionError(f"Negative metric value is invalid: {parsed}.")
    return parsed, "present"


def ingest_ai_clicks_csv(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    filename: str,
    csv_bytes: bytes,
    column_mapping: dict[str, str],
    import_version: str = "v1",
    settings: Settings,
) -> AiClickImport:
    """Validate, deduplicate, and ingest an AI clicks CSV while preserving missing/suppressed states."""
    if not csv_bytes.strip():
        raise CsvIngestionError("CSV payload is empty.")

    content_sha256 = hashlib.sha256(csv_bytes).hexdigest()
    existing = db.scalar(
        select(AiClickImport).where(
            AiClickImport.tenant_id == tenant_id,
            AiClickImport.business_id == business_id,
            AiClickImport.content_sha256 == content_sha256,
            AiClickImport.import_version == import_version,
        )
    )
    if existing is not None:
        raise DuplicateImportError(
            f"Duplicate import: '{filename}' (sha256={content_sha256[:12]}...) already imported as {import_version}."
        )

    if "query_group" not in column_mapping or not column_mapping["query_group"].strip():
        raise CsvIngestionError("column_mapping must include 'query_group'.")

    text_stream = io.StringIO(csv_bytes.decode("utf-8-sig"))
    reader = csv.DictReader(text_stream)
    if not reader.fieldnames:
        raise CsvIngestionError("CSV header row is missing.")

    header_set = set(reader.fieldnames)
    for logical_col, csv_col in column_mapping.items():
        if csv_col and csv_col not in header_set:
            raise CsvIngestionError(
                f"Mapped CSV column '{csv_col}' for '{logical_col}' not found in header {reader.fieldnames}."
            )

    # Store raw CSV in evidence object storage
    storage = create_object_storage(settings)
    stored = storage.put_object(tenant_id=tenant_id, data=csv_bytes, content_type="text/csv")
    ev_obj = EvidenceObject(
        tenant_id=tenant_id,
        object_key=stored.object_key,
        content_sha256=stored.content_sha256,
        content_type="text/csv",
        byte_size=stored.byte_size,
        storage_backend=stored.storage_backend,
    )
    db.add(ev_obj)
    db.flush()

    batch = AiClickImport(
        tenant_id=tenant_id,
        business_id=business_id,
        source_type="csv_upload",
        import_version=import_version,
        filename=filename,
        content_sha256=content_sha256,
        column_mapping=dict(column_mapping),
        row_count=0,
        status="completed",
        evidence_object_id=ev_obj.id,
    )
    db.add(batch)
    db.flush()

    qg_col = column_mapping["query_group"]
    clicks_col = column_mapping.get("ai_clicks")
    impr_col = column_mapping.get("impressions")
    provider_col = column_mapping.get("provider")
    date_col = column_mapping.get("metric_date")

    parsed_rows: list[AiClickRow] = []
    for idx, raw_row in enumerate(reader, start=1):
        query_group = (raw_row.get(qg_col) or "").strip()
        if not query_group:
            raise CsvIngestionError(f"Row {idx}: '{qg_col}' (query_group) cannot be empty.")

        ai_clicks, ai_clicks_state = (
            parse_metric_cell(raw_row.get(clicks_col)) if clicks_col else (None, "unavailable")
        )
        impressions, impressions_state = (
            parse_metric_cell(raw_row.get(impr_col)) if impr_col else (None, "unavailable")
        )

        metric_dt: date | None = None
        if date_col and (raw_row.get(date_col) or "").strip():
            try:
                metric_dt = date.fromisoformat(str(raw_row[date_col]).strip())
            except ValueError as exc:
                raise CsvIngestionError(f"Row {idx}: invalid ISO date '{raw_row[date_col]}'.") from exc

        provider_val = (raw_row.get(provider_col) or "").strip() or None if provider_col else None
        parsed_rows.append(
            AiClickRow(
                tenant_id=tenant_id,
                import_id=batch.id,
                business_id=business_id,
                query_group=query_group[:512],
                provider=provider_val[:64] if provider_val else None,
                metric_date=metric_dt,
                ai_clicks=ai_clicks,
                ai_clicks_state=ai_clicks_state,
                impressions=impressions,
                impressions_state=impressions_state,
                raw_row={str(k): str(v) if v is not None else "" for k, v in raw_row.items()},
            )
        )

    if not parsed_rows:
        raise CsvIngestionError("CSV contains a header but zero data rows.")

    db.add_all(parsed_rows)
    batch.row_count = len(parsed_rows)
    db.flush()
    return batch
