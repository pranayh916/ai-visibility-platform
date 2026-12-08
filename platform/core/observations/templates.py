"""Versioned trade prompt template loader and validator (P0-11)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_TEMPLATES_DIR = Path("fixtures/prompt_templates")


class TradePromptItem(BaseModel):
    prompt_id: str
    trade_category: str
    prompt_text: str = Field(min_length=10)
    intent: Literal[
        "informational",
        "commercial",
        "problem",
        "service_selection",
        "local_buyer",
    ]
    tags: list[str] = Field(min_length=1)
    version: str
    review_status: Literal["reviewed", "draft"]


class TradePromptTemplate(BaseModel):
    trade_category: str
    display_name: str
    version: str
    review_status: Literal["reviewed", "draft"]
    reviewed_by: str
    reviewed_at: str
    review_notes: str
    prompts: list[TradePromptItem] = Field(min_length=20, max_length=20)


def load_trade_template(
    trade_category: str,
    templates_dir: Path | str = DEFAULT_TEMPLATES_DIR,
) -> TradePromptTemplate:
    base = Path(templates_dir)
    path = base / f"{trade_category.lower()}_v1.json"
    if not path.exists():
        raise FileNotFoundError(
            f"Trade template not found for '{trade_category}' at {path}."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    template = TradePromptTemplate.model_validate(data)
    if template.review_status != "reviewed":
        raise ValueError(f"Trade template '{trade_category}' is not reviewed.")
    return template


def render_prompt_for_location(prompt_text: str, *, city: str, state: str) -> str:
    return prompt_text.replace("{city}", city).replace("{state}", state)
