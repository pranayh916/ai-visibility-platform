"""Prompt Panel Builder service (P1-04) reusing Phase 0 trade templates."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.audits.models import PromptPanel, PromptPanelItem
from core.entities.models import Business
from core.observations.templates import load_trade_template, render_prompt_for_location

VALID_PROMPT_TYPES = ("question", "commercial", "problem", "long_tail")
VALID_JOURNEY_STAGES = ("awareness", "consideration", "decision", "retention")

_INTENT_TO_PROMPT_TYPE = {
    "informational": "question",
    "commercial": "commercial",
    "problem": "problem",
    "service_selection": "long_tail",
    "local_buyer": "commercial",
}

_INTENT_TO_JOURNEY = {
    "informational": "awareness",
    "problem": "awareness",
    "commercial": "consideration",
    "service_selection": "decision",
    "local_buyer": "decision",
}


class PanelError(ValueError):
    """Base error for Prompt Panel operations."""


class FrozenPanelError(PanelError):
    """Raised when attempting to modify a frozen or superseded panel."""


def _next_panel_version(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    reporting_period: str,
) -> int:
    max_ver = db.scalar(
        select(func.max(PromptPanel.panel_version)).where(
            PromptPanel.tenant_id == tenant_id,
            PromptPanel.business_id == business_id,
            PromptPanel.reporting_period == reporting_period,
        )
    )
    return int(max_ver or 0) + 1


def create_prompt_panel_for_business(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business: Business,
    actor_user_id: uuid.UUID | None,
    reporting_period: str,
    panel_name: str | None = None,
) -> PromptPanel:
    """Generate a 20-prompt panel for a business using Phase 0 trade templates."""
    city = business.city or "Dayton"
    state = business.state or "OH"
    location_ctx = f"{city}, {state}"
    trade = business.trade_category.lower()

    try:
        template = load_trade_template(trade)
    except FileNotFoundError:
        template = load_trade_template("hvac")

    version_num = _next_panel_version(
        db,
        tenant_id=tenant_id,
        business_id=business.id,
        reporting_period=reporting_period,
    )
    panel = PromptPanel(
        tenant_id=tenant_id,
        business_id=business.id,
        panel_name=panel_name or f"{business.name} — {reporting_period} (v{version_num})",
        reporting_period=reporting_period,
        panel_version=version_num,
        status="draft",
        trade_category=business.trade_category,
        template_version=template.version,
        created_by_user_id=actor_user_id,
    )
    db.add(panel)
    db.flush()

    items: list[PromptPanelItem] = []
    for idx, tpl_item in enumerate(template.prompts, start=1):
        rendered = render_prompt_for_location(tpl_item.prompt_text, city=city, state=state)
        # Inject business context for branded/comparison prompt slot if applicable, else keep natural
        if idx == 20:
            rendered = f"{rendered} (Compare options including {business.name} in {location_ctx})"
        prompt_type = _INTENT_TO_PROMPT_TYPE.get(tpl_item.intent, "question")
        journey_stage = _INTENT_TO_JOURNEY.get(tpl_item.intent, "consideration")
        tags = sorted(set(tpl_item.tags) | {journey_stage, prompt_type, location_ctx})
        items.append(
            PromptPanelItem(
                tenant_id=tenant_id,
                panel_id=panel.id,
                position=idx,
                prompt_code=tpl_item.prompt_id,
                prompt_text=rendered,
                prompt_type=prompt_type,
                journey_stage=journey_stage,
                intent=tpl_item.intent,
                location_context=location_ctx,
                tags=tags,
                prompt_version=tpl_item.version,
                is_edited=False,
            )
        )

    db.add_all(items)
    db.flush()
    return panel


def get_panel_with_items(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
) -> tuple[PromptPanel, list[PromptPanelItem]]:
    panel = db.scalar(
        select(PromptPanel).where(
            PromptPanel.tenant_id == tenant_id,
            PromptPanel.id == panel_id,
        )
    )
    if panel is None:
        raise PanelError("Prompt panel not found.")
    items = list(
        db.scalars(
            select(PromptPanelItem)
            .where(
                PromptPanelItem.tenant_id == tenant_id,
                PromptPanelItem.panel_id == panel.id,
            )
            .order_by(PromptPanelItem.position.asc())
        ).all()
    )
    return panel, items


def update_panel_item(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    item_id: uuid.UUID,
    prompt_text: str | None = None,
    prompt_type: str | None = None,
    journey_stage: str | None = None,
    intent: str | None = None,
    tags: list[str] | None = None,
) -> PromptPanelItem:
    panel, _ = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.status != "draft":
        raise FrozenPanelError(
            f"Panel v{panel.panel_version} is '{panel.status}' and cannot be modified. Create a new version instead."
        )

    item = db.scalar(
        select(PromptPanelItem).where(
            PromptPanelItem.tenant_id == tenant_id,
            PromptPanelItem.panel_id == panel.id,
            PromptPanelItem.id == item_id,
        )
    )
    if item is None:
        raise PanelError("Prompt panel item not found.")

    if prompt_text is not None:
        cleaned = prompt_text.strip()
        if len(cleaned) < 10:
            raise PanelError("Prompt text must be at least 10 characters.")
        item.prompt_text = cleaned
    if prompt_type is not None:
        if prompt_type not in VALID_PROMPT_TYPES:
            raise PanelError(f"Invalid prompt_type '{prompt_type}'.")
        item.prompt_type = prompt_type
    if journey_stage is not None:
        if journey_stage not in VALID_JOURNEY_STAGES:
            raise PanelError(f"Invalid journey_stage '{journey_stage}'.")
        item.journey_stage = journey_stage
    if intent is not None:
        item.intent = intent.strip()
    if tags is not None:
        item.tags = [t.strip() for t in tags if t.strip()]

    item.is_edited = True
    db.flush()
    return item


def freeze_panel(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> PromptPanel:
    panel, items = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    if panel.status == "frozen":
        return panel
    if panel.status != "draft":
        raise FrozenPanelError(f"Cannot freeze panel in status '{panel.status}'.")
    if len(items) != 20:
        raise PanelError(f"Panel must contain exactly 20 prompts before freezing (found {len(items)}).")

    panel.status = "frozen"
    panel.frozen_at = datetime.now(UTC)
    panel.frozen_by_user_id = actor_user_id
    db.flush()
    return panel


def create_new_panel_version(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    panel_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> PromptPanel:
    """Clone an existing panel into a new draft version while keeping history intact."""
    old_panel, old_items = get_panel_with_items(db, tenant_id=tenant_id, panel_id=panel_id)
    next_ver = _next_panel_version(
        db,
        tenant_id=tenant_id,
        business_id=old_panel.business_id,
        reporting_period=old_panel.reporting_period,
    )
    new_panel = PromptPanel(
        tenant_id=tenant_id,
        business_id=old_panel.business_id,
        panel_name=f"{old_panel.panel_name.split(' (v')[0]} (v{next_ver})",
        reporting_period=old_panel.reporting_period,
        panel_version=next_ver,
        status="draft",
        trade_category=old_panel.trade_category,
        template_version=old_panel.template_version,
        parent_panel_id=old_panel.id,
        created_by_user_id=actor_user_id,
    )
    db.add(new_panel)
    db.flush()

    cloned_items = [
        PromptPanelItem(
            tenant_id=tenant_id,
            panel_id=new_panel.id,
            position=item.position,
            prompt_code=item.prompt_code,
            prompt_text=item.prompt_text,
            prompt_type=item.prompt_type,
            journey_stage=item.journey_stage,
            intent=item.intent,
            location_context=item.location_context,
            tags=list(item.tags),
            prompt_version=f"{old_panel.panel_version}.{next_ver}",
            is_edited=item.is_edited,
        )
        for item in old_items
    ]
    db.add_all(cloned_items)
    db.flush()
    return new_panel
