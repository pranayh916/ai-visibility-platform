"""Phase 0 Initial CLI Pilot Audit (P0-10).

Runs a basic AI visibility pilot audit for a configured business:
1. Loads 20 reviewed trade prompts (P0-11).
2. Executes configured AI provider connectors (OpenAI, Gemini, Perplexity) or records
   blocked status when credentials are missing (never fabricating live answers).
3. Checks robots.txt and JSON-LD presence/validity via SecureWebsiteFetcher (P0-09).
4. Saves raw evidence JSON with SHA-256 hash.
5. Generates a clean one-page PDF report (< 2 MB) including duration and cost summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import FetcherPolicyError, SSRFBlockedError
from core.config import Settings, get_settings
from core.connectors.base import (
    AIProviderConnector,
    MissingCredentialsError,
    PricingCatalog,
    ProviderError,
    ProviderRequest,
)
from core.connectors.gemini_adapter import GeminiConnector
from core.connectors.openai_adapter import OpenAIConnector
from core.connectors.perplexity_adapter import PerplexityConnector
from core.observations.templates import load_trade_template, render_prompt_for_location


@dataclass
class WebsiteCheckResult:
    website_url: str
    robots_checked: bool = False
    robots_status_code: int | None = None
    robots_present: bool = False
    robots_error: str | None = None
    homepage_status_code: int | None = None
    homepage_error: str | None = None
    json_ld_blocks_found: int = 0
    json_ld_valid_blocks: int = 0
    json_ld_errors: list[str] = field(default_factory=list)
    json_ld_types: list[str] = field(default_factory=list)
    evidence_hashes: dict[str, str] = field(default_factory=dict)


@dataclass
class PilotAuditSummary:
    business_name: str
    website_url: str
    trade_category: str
    city: str
    state: str
    audit_timestamp: str
    duration_seconds: float
    execution_status: str  # completed | incomplete_missing_credentials | fixture_test
    prompts_total: int
    provider_results: dict[str, dict[str, Any]]
    website_checks: WebsiteCheckResult
    total_estimated_cost_minor: int | None
    cost_currency: str
    cost_basis: str
    evidence_file: str
    evidence_sha256: str
    pdf_file: str


def check_website_basics(
    website_url: str,
    fetcher: SecureWebsiteFetcher,
) -> WebsiteCheckResult:
    result = WebsiteCheckResult(website_url=website_url)
    parsed = urlparse(website_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    # 1. Check robots.txt
    try:
        robots_ev = fetcher.fetch(robots_url, respect_robots=False)
        result.robots_checked = True
        result.robots_status_code = robots_ev.status_code
        result.robots_present = robots_ev.status_code == 200 and len(robots_ev.body.strip()) > 0
        result.evidence_hashes["robots_txt"] = robots_ev.content_sha256
    except (SSRFBlockedError, FetcherPolicyError, httpx.HTTPError) as exc:
        result.robots_error = str(exc)

    # 2. Check homepage & JSON-LD presence + JSON syntax validity
    try:
        page_ev = fetcher.fetch(website_url, respect_robots=False)
        result.homepage_status_code = page_ev.status_code
        result.evidence_hashes["homepage"] = page_ev.content_sha256
        html = page_ev.body.decode("utf-8", errors="replace")
        soup = BeautifulSoup(html, "html.parser")
        scripts = soup.find_all("script", attrs={"type": "application/ld+json"})
        result.json_ld_blocks_found = len(scripts)
        for idx, script in enumerate(scripts, start=1):
            raw = (script.string or script.get_text() or "").strip()
            if not raw:
                result.json_ld_errors.append(f"Block #{idx}: empty JSON-LD script tag")
                continue
            try:
                parsed_json = json.loads(raw)
                result.json_ld_valid_blocks += 1
                items = parsed_json if isinstance(parsed_json, list) else [parsed_json]
                for item in items:
                    if isinstance(item, dict) and "@type" in item:
                        t = item["@type"]
                        if isinstance(t, list):
                            result.json_ld_types.extend(str(x) for x in t)
                        else:
                            result.json_ld_types.append(str(t))
            except json.JSONDecodeError as exc:
                result.json_ld_errors.append(f"Block #{idx}: invalid JSON ({exc.msg})")
    except (SSRFBlockedError, FetcherPolicyError, httpx.HTTPError) as exc:
        result.homepage_error = str(exc)

    return result


def generate_one_page_pdf(summary: PilotAuditSummary, pdf_path: Path) -> Path:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pdf_path), pagesize=letter)
    _width, height = letter

    y = height - 0.75 * inch
    c.setFont("Helvetica-Bold", 16)
    c.drawString(0.75 * inch, y, "AI Visibility Platform — Phase 0 Pilot Audit Report")
    y -= 0.28 * inch

    c.setFont("Helvetica", 10)
    c.drawString(0.75 * inch, y, f"Business: {summary.business_name} ({summary.city}, {summary.state})")
    y -= 0.18 * inch
    c.drawString(0.75 * inch, y, f"Website: {summary.website_url}")
    y -= 0.18 * inch
    c.drawString(
        0.75 * inch,
        y,
        f"Trade: {summary.trade_category} | Audit Date (UTC): {summary.audit_timestamp}",
    )
    y -= 0.18 * inch
    c.drawString(
        0.75 * inch,
        y,
        f"Execution Status: {summary.execution_status} | Duration: {summary.duration_seconds:.2f}s",
    )
    y -= 0.30 * inch

    c.setFont("Helvetica-Bold", 12)
    c.drawString(0.75 * inch, y, "1. Provider & Prompt Execution Summary")
    y -= 0.22 * inch
    c.setFont("Helvetica", 9.5)
    c.drawString(0.75 * inch, y, f"Reviewed Trade Prompts Loaded: {summary.prompts_total}")
    y -= 0.18 * inch
    for pname, pinfo in summary.provider_results.items():
        line = (
            f"  - {pname.upper()}: status={pinfo['status']} | "
            f"succeeded={pinfo['succeeded']}/{summary.prompts_total} | "
            f"failed={pinfo['failed']} | model={pinfo.get('model', 'n/a')}"
        )
        c.drawString(0.75 * inch, y, line[:105])
        y -= 0.17 * inch

    y -= 0.18 * inch
    c.setFont("Helvetica-Bold", 12)
    c.drawString(0.75 * inch, y, "2. Basic Website Technical Checks")
    y -= 0.22 * inch
    c.setFont("Helvetica", 9.5)
    wc = summary.website_checks
    robots_line = (
        f"robots.txt: present={wc.robots_present} (HTTP {wc.robots_status_code})"
        if not wc.robots_error
        else f"robots.txt: error ({wc.robots_error[:75]})"
    )
    c.drawString(0.75 * inch, y, robots_line)
    y -= 0.18 * inch
    jsonld_line = (
        f"JSON-LD: found={wc.json_ld_blocks_found}, valid={wc.json_ld_valid_blocks}, "
        f"types={', '.join(wc.json_ld_types) or 'none'}"
        if not wc.homepage_error
        else f"Homepage fetch error: {wc.homepage_error[:75]}"
    )
    c.drawString(0.75 * inch, y, jsonld_line[:105])
    y -= 0.30 * inch

    c.setFont("Helvetica-Bold", 12)
    c.drawString(0.75 * inch, y, "3. Cost & Evidence References")
    y -= 0.22 * inch
    c.setFont("Helvetica", 9.5)
    if summary.total_estimated_cost_minor is not None:
        usd_val = summary.total_estimated_cost_minor / 1_000_000
        cost_str = f"{summary.cost_currency} {usd_val:.6f} ({summary.total_estimated_cost_minor} minor units, basis={summary.cost_basis})"
    else:
        cost_str = f"Unavailable (basis={summary.cost_basis})"
    c.drawString(0.75 * inch, y, f"Recorded Cost: {cost_str}")
    y -= 0.18 * inch
    c.drawString(0.75 * inch, y, f"Raw Evidence File: {Path(summary.evidence_file).name}")
    y -= 0.18 * inch
    c.drawString(0.75 * inch, y, f"Evidence SHA-256: {summary.evidence_sha256}")

    c.showPage()
    c.save()
    return pdf_path


def build_connectors(
    settings: Settings,
    provider_names: list[str],
    pricing: PricingCatalog,
    transports: dict[str, httpx.BaseTransport] | None = None,
    override_api_keys: dict[str, str] | None = None,
) -> dict[str, AIProviderConnector]:
    transports = transports or {}
    override_api_keys = override_api_keys or {}
    registry: dict[str, AIProviderConnector] = {}
    for name in provider_names:
        lower = name.strip().lower()
        if lower == "openai":
            registry["openai"] = OpenAIConnector(
                api_key=override_api_keys.get("openai", settings.openai_api_key.get_secret_value()),
                default_model=settings.openai_default_model,
                timeout_seconds=settings.ai_request_timeout_seconds,
                pricing_catalog=pricing,
                transport=transports.get("openai"),
            )
        elif lower == "gemini":
            registry["gemini"] = GeminiConnector(
                api_key=override_api_keys.get("gemini", settings.gemini_api_key.get_secret_value()),
                default_model=settings.gemini_default_model,
                timeout_seconds=settings.ai_request_timeout_seconds,
                pricing_catalog=pricing,
                transport=transports.get("gemini"),
            )
        elif lower == "perplexity":
            registry["perplexity"] = PerplexityConnector(
                api_key=override_api_keys.get(
                    "perplexity", settings.perplexity_api_key.get_secret_value()
                ),
                default_model=settings.perplexity_default_model,
                timeout_seconds=settings.ai_request_timeout_seconds,
                pricing_catalog=pricing,
                transport=transports.get("perplexity"),
            )
    return registry


def run_pilot_audit(
    *,
    business_name: str,
    website_url: str,
    trade_category: str,
    city: str = "Dayton",
    state: str = "OH",
    output_dir: Path | str = Path("reports"),
    provider_names: list[str] | None = None,
    settings: Settings | None = None,
    fetcher: SecureWebsiteFetcher | None = None,
    provider_transports: dict[str, httpx.BaseTransport] | None = None,
    override_api_keys: dict[str, str] | None = None,
    is_fixture_run: bool = False,
) -> PilotAuditSummary:
    started = time.perf_counter()
    settings = settings or get_settings()
    providers = provider_names or ["openai", "gemini", "perplexity"]
    pricing = PricingCatalog(settings.pricing_config_file)
    template = load_trade_template(trade_category)

    connectors = build_connectors(
        settings,
        providers,
        pricing,
        transports=provider_transports,
        override_api_keys=override_api_keys,
    )

    website_fetcher = fetcher or SecureWebsiteFetcher(
        connect_timeout_seconds=settings.fetcher_connect_timeout_seconds,
        read_timeout_seconds=settings.fetcher_read_timeout_seconds,
        max_response_bytes=settings.fetcher_max_response_bytes,
        max_redirects=settings.fetcher_max_redirects,
        user_agent=settings.fetcher_user_agent,
    )
    website_checks = check_website_basics(website_url, website_fetcher)

    provider_results: dict[str, dict[str, Any]] = {}
    raw_observations: list[dict[str, Any]] = []
    total_cost_minor = 0
    has_any_cost = False
    any_missing_creds = False

    for pname, connector in connectors.items():
        if not connector.is_configured:
            any_missing_creds = True
            provider_results[pname] = {
                "status": "blocked_missing_credentials",
                "model": connector.default_model,
                "succeeded": 0,
                "failed": len(template.prompts),
                "error": f"{pname.upper()} API key is not configured.",
            }
            continue

        succeeded = 0
        failed = 0
        errors: list[str] = []
        for item in template.prompts:
            rendered = render_prompt_for_location(item.prompt_text, city=city, state=state)
            try:
                resp = connector.query(ProviderRequest(prompt=rendered, web_search_enabled=True))
                succeeded += 1
                if resp.cost.amount_minor is not None:
                    total_cost_minor += resp.cost.amount_minor
                    has_any_cost = True
                raw_observations.append(
                    {
                        "prompt_id": item.prompt_id,
                        "prompt": rendered,
                        "provider": resp.provider,
                        "model": resp.model,
                        "answer_text": resp.answer_text,
                        "citations": [c.model_dump() for c in resp.citations],
                        "usage": resp.usage.model_dump(),
                        "cost": resp.cost.model_dump(),
                        "requested_at": resp.requested_at.isoformat(),
                    }
                )
            except (MissingCredentialsError, ProviderError) as exc:
                failed += 1
                errors.append(f"{item.prompt_id}: {exc}")

        provider_results[pname] = {
            "status": "completed" if failed == 0 else "partial",
            "model": connector.default_model,
            "succeeded": succeeded,
            "failed": failed,
            "errors": errors[:5],
        }

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in business_name).strip("-")
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    evidence_path = out_dir / f"{slug}_{timestamp}_evidence.json"
    pdf_path = out_dir / f"{slug}_{timestamp}_audit.pdf"

    evidence_payload = {
        "business_name": business_name,
        "website_url": website_url,
        "trade_category": trade_category,
        "city": city,
        "state": state,
        "audit_timestamp": datetime.now(UTC).isoformat(),
        "is_fixture_run": is_fixture_run,
        "provider_results": provider_results,
        "website_checks": website_checks.__dict__,
        "observations": raw_observations,
    }
    evidence_bytes = json.dumps(evidence_payload, indent=2).encode("utf-8")
    evidence_path.write_bytes(evidence_bytes)
    evidence_sha = hashlib.sha256(evidence_bytes).hexdigest()

    duration = time.perf_counter() - started
    if is_fixture_run:
        exec_status = "fixture_test"
    elif any_missing_creds:
        exec_status = "incomplete_missing_credentials"
    else:
        exec_status = "completed"

    summary = PilotAuditSummary(
        business_name=business_name,
        website_url=website_url,
        trade_category=trade_category,
        city=city,
        state=state,
        audit_timestamp=datetime.now(UTC).isoformat(),
        duration_seconds=duration,
        execution_status=exec_status,
        prompts_total=len(template.prompts),
        provider_results=provider_results,
        website_checks=website_checks,
        total_estimated_cost_minor=total_cost_minor if has_any_cost else None,
        cost_currency=pricing.currency,
        cost_basis="estimated" if has_any_cost else "unavailable",
        evidence_file=str(evidence_path),
        evidence_sha256=evidence_sha,
        pdf_file=str(pdf_path),
    )
    generate_one_page_pdf(summary, pdf_path)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Visibility Platform — Phase 0 Pilot Audit CLI")
    parser.add_argument("--business-name", required=True, help="Target business name")
    parser.add_argument("--website-url", required=True, help="Target business website URL")
    parser.add_argument("--trade", required=True, choices=["hvac", "plumbing"], help="Trade template")
    parser.add_argument("--city", default="Dayton", help="City (default: Dayton)")
    parser.add_argument("--state", default="OH", help="State (default: OH)")
    parser.add_argument("--providers", default="openai,gemini,perplexity", help="Comma-separated providers")
    parser.add_argument("--output-dir", default="reports", help="Output directory for evidence & PDF")
    args = parser.parse_args(argv)

    summary = run_pilot_audit(
        business_name=args.business_name,
        website_url=args.website_url,
        trade_category=args.trade,
        city=args.city,
        state=args.state,
        output_dir=args.output_dir,
        provider_names=[p.strip() for p in args.providers.split(",") if p.strip()],
    )
    print(json.dumps(
        {
            "business_name": summary.business_name,
            "execution_status": summary.execution_status,
            "duration_seconds": round(summary.duration_seconds, 2),
            "prompts_total": summary.prompts_total,
            "provider_results": summary.provider_results,
            "evidence_file": summary.evidence_file,
            "pdf_file": summary.pdf_file,
        },
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
