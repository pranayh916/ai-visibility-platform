"""Consumer-Surface Calibration Set & API-vs-Consumer Agreement Engine (P1-07)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.audits.models import CalibrationDataset, CalibrationPair

DEFAULT_CALIBRATION_FIXTURE = Path("fixtures/labelled_cases/p1_consumer_calibration_sample.json")
VALID_PROVENANCES = ("synthetic_sample", "permitted_consumer_sample", "human_reviewed")


class CalibrationError(ValueError):
    """Raised on invalid calibration dataset or evaluation request."""


@dataclass(frozen=True)
class CalibrationEvaluationResult:
    dataset_id: uuid.UUID
    dataset_name: str
    version: str
    provenance: str
    independently_human_reviewed: bool
    sample_size: int
    mention_agreement_count: int
    mention_agreement_rate: float | None
    role_agreement_count: int
    role_agreement_rate: float | None
    per_provider: dict[str, dict[str, Any]]
    methodology: str
    limitations: str


def create_calibration_dataset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    name: str,
    version: str,
    provenance: str,
    independently_human_reviewed: bool,
    methodology: str,
    limitations: str,
    pairs: list[dict[str, Any]],
    actor_user_id: uuid.UUID | None,
) -> CalibrationDataset:
    if provenance not in VALID_PROVENANCES:
        raise CalibrationError(f"Invalid provenance '{provenance}'.")
    if provenance == "synthetic_sample" and independently_human_reviewed:
        raise CalibrationError("Synthetic calibration samples cannot be marked independently_human_reviewed=True.")

    existing = db.scalar(
        select(CalibrationDataset).where(
            CalibrationDataset.tenant_id == tenant_id,
            CalibrationDataset.name == name.strip(),
            CalibrationDataset.version == version.strip(),
        )
    )
    if existing is not None:
        raise CalibrationError(f"Calibration dataset '{name}' ({version}) already exists.")

    ds = CalibrationDataset(
        tenant_id=tenant_id,
        name=name.strip(),
        version=version.strip(),
        provenance=provenance,
        independently_human_reviewed=independently_human_reviewed,
        methodology=methodology.strip(),
        limitations=limitations.strip(),
        created_by_user_id=actor_user_id,
    )
    db.add(ds)
    db.flush()

    review_status = "reviewed" if independently_human_reviewed else "synthetic_unreviewed"
    pair_rows: list[CalibrationPair] = []
    for item in pairs:
        api_m = bool(item["api_brand_mentioned"])
        con_m = bool(item["consumer_brand_mentioned"])
        api_r = str(item["api_brand_role"])
        con_r = str(item["consumer_brand_role"])
        obs_date = (
            item["observed_on"]
            if isinstance(item["observed_on"], date)
            else date.fromisoformat(str(item["observed_on"]))
        )
        pair_rows.append(
            CalibrationPair(
                tenant_id=tenant_id,
                dataset_id=ds.id,
                provider=str(item["provider"]).lower(),
                model=str(item["model"]),
                prompt_text=str(item["prompt_text"]),
                panel_version=int(item.get("panel_version", 1)),
                observed_on=obs_date,
                api_observation_id=item.get("api_observation_id"),
                consumer_observation_id=item.get("consumer_observation_id"),
                api_brand_mentioned=api_m,
                consumer_brand_mentioned=con_m,
                api_brand_role=api_r,
                consumer_brand_role=con_r,
                agreement_match=(api_m == con_m),
                review_status=review_status,
                notes=item.get("notes"),
            )
        )

    db.add_all(pair_rows)
    db.flush()
    return ds


def load_sample_calibration_dataset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    fixture_path: Path = DEFAULT_CALIBRATION_FIXTURE,
) -> CalibrationDataset:
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    return create_calibration_dataset(
        db,
        tenant_id=tenant_id,
        name=data["name"],
        version=data["version"],
        provenance=data["provenance"],
        independently_human_reviewed=bool(data.get("independently_human_reviewed", False)),
        methodology=data["methodology"],
        limitations=data["limitations"],
        pairs=list(data["pairs"]),
        actor_user_id=actor_user_id,
    )


def evaluate_calibration_dataset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    dataset_id: uuid.UUID,
) -> CalibrationEvaluationResult:
    ds = db.scalar(
        select(CalibrationDataset).where(
            CalibrationDataset.tenant_id == tenant_id,
            CalibrationDataset.id == dataset_id,
        )
    )
    if ds is None:
        raise CalibrationError("Calibration dataset not found.")

    pairs = list(
        db.scalars(
            select(CalibrationPair).where(
                CalibrationPair.tenant_id == tenant_id,
                CalibrationPair.dataset_id == ds.id,
            )
        ).all()
    )
    n = len(pairs)
    mention_matches = sum(1 for p in pairs if p.api_brand_mentioned == p.consumer_brand_mentioned)
    role_matches = sum(1 for p in pairs if p.api_brand_role == p.consumer_brand_role)

    per_provider: dict[str, dict[str, Any]] = {}
    for p in pairs:
        bucket = per_provider.setdefault(
            p.provider,
            {"sample_size": 0, "mention_matches": 0, "role_matches": 0},
        )
        bucket["sample_size"] += 1
        if p.api_brand_mentioned == p.consumer_brand_mentioned:
            bucket["mention_matches"] += 1
        if p.api_brand_role == p.consumer_brand_role:
            bucket["role_matches"] += 1

    for bucket in per_provider.values():
        cnt = bucket["sample_size"]
        bucket["mention_agreement_rate"] = round(bucket["mention_matches"] / cnt, 4) if cnt else None
        bucket["role_agreement_rate"] = round(bucket["role_matches"] / cnt, 4) if cnt else None

    return CalibrationEvaluationResult(
        dataset_id=ds.id,
        dataset_name=ds.name,
        version=ds.version,
        provenance=ds.provenance,
        independently_human_reviewed=ds.independently_human_reviewed,
        sample_size=n,
        mention_agreement_count=mention_matches,
        mention_agreement_rate=round(mention_matches / n, 4) if n else None,
        role_agreement_count=role_matches,
        role_agreement_rate=round(role_matches / n, 4) if n else None,
        per_provider=per_provider,
        methodology=ds.methodology,
        limitations=ds.limitations,
    )
