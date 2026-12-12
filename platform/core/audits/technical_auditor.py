"""Technical Website Auditor (P1-08) using SSRF-safe SecureWebsiteFetcher."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup, Tag
from sqlalchemy import select
from sqlalchemy.orm import Session

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import FetcherPolicyError, SSRFBlockedError
from core.audits.models import TechnicalAuditRun, TechnicalFinding
from core.config import Settings
from core.entities.context import build_business_context
from core.entities.models import Business
from core.evidence.models import EvidenceObject, EvidenceRecord
from core.evidence.storage import create_object_storage

AI_BOT_USER_AGENTS = (
    "OAI-SearchBot",
    "PerplexityBot",
    "ClaudeBot",
    "Google-Extended",
    "Googlebot",
)

IMPORTANT_PAGE_KEYWORDS = (
    "faq",
    "service",
    "pricing",
    "about",
    "contact",
    "product",
    "menu",
    "admissions",
    "program",
    "branch",
    "location",
)


def parse_robots_bot_policies(robots_txt: str | None, *, base_url: str) -> dict[str, str]:
    """Evaluate robots.txt rules separately for each AI crawler and Googlebot."""
    if robots_txt is None or not robots_txt.strip():
        return dict.fromkeys(AI_BOT_USER_AGENTS, "unspecified")

    parser = RobotFileParser()
    lines = robots_txt.splitlines()
    parser.parse(lines)
    declared_agents = {
        line.split(":", 1)[1].strip().lower()
        for line in lines
        if line.strip().lower().startswith("user-agent:")
    }
    target = urljoin(base_url, "/")
    policies: dict[str, str] = {}
    for ua in AI_BOT_USER_AGENTS:
        if not parser.can_fetch(ua, target):
            policies[ua] = "blocked"
        elif ua.lower() in declared_agents or "*" in declared_agents:
            policies[ua] = "allowed"
        else:
            policies[ua] = "unspecified"
    return policies


def inspect_html_technical_signals(html: str, *, url: str) -> dict[str, Any]:
    """Extract JSON-LD, Q&A, metadata, and internal links from a single HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    meta_desc_tag = soup.find("meta", attrs={"name": "description"})
    meta_desc = (
        str(meta_desc_tag.get("content", "")).strip()
        if isinstance(meta_desc_tag, Tag)
        else ""
    )
    canonical_tag = soup.find("link", attrs={"rel": "canonical"})
    canonical = (
        str(canonical_tag.get("href", "")).strip()
        if isinstance(canonical_tag, Tag)
        else ""
    )
    viewport_tag = soup.find("meta", attrs={"name": "viewport"})
    has_viewport = bool(
        isinstance(viewport_tag, Tag) and str(viewport_tag.get("content", "")).strip()
    )
    og_title = bool(soup.find("meta", attrs={"property": "og:title"}))
    h1_count = len(soup.find_all("h1"))

    # JSON-LD validation
    json_ld_blocks = 0
    json_ld_valid = 0
    json_ld_errors: list[str] = []
    json_ld_types: list[str] = []
    for idx, script in enumerate(soup.find_all("script", attrs={"type": "application/ld+json"}), start=1):
        json_ld_blocks += 1
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            json_ld_errors.append(f"JSON-LD block #{idx} is empty.")
            continue
        try:
            parsed = json.loads(raw)
            json_ld_valid += 1
            items = parsed if isinstance(parsed, list) else [parsed]
            for item in items:
                if isinstance(item, dict) and "@type" in item:
                    t_val = item["@type"]
                    if isinstance(t_val, list):
                        json_ld_types.extend(str(x) for x in t_val)
                    else:
                        json_ld_types.append(str(t_val))
        except json.JSONDecodeError as exc:
            json_ld_errors.append(f"JSON-LD block #{idx} invalid JSON: {exc.msg}")

    # Visible Q&A detection
    qa_headings = [
        h.get_text(" ", strip=True)
        for h in soup.find_all(["h2", "h3", "summary"])
        if "?" in h.get_text() or "faq" in h.get_text().lower()
    ]
    visible_qa_present = bool(qa_headings or "FAQPage" in json_ld_types)

    # Same-origin internal links
    parsed_base = urlparse(url)
    internal_links: list[str] = []
    for a_tag in soup.find_all("a", href=True):
        href = str(a_tag["href"]).strip()
        if not href or href.startswith("#") or href.startswith("mailto:") or href.startswith("tel:"):
            continue
        joined = urljoin(url, href).split("#")[0]
        p_link = urlparse(joined)
        if p_link.scheme in {"http", "https"} and p_link.netloc == parsed_base.netloc:
            if joined not in internal_links:
                internal_links.append(joined)

    return {
        "title": title,
        "meta_description": meta_desc,
        "canonical": canonical,
        "has_viewport": has_viewport,
        "has_og_title": og_title,
        "h1_count": h1_count,
        "json_ld_blocks": json_ld_blocks,
        "json_ld_valid": json_ld_valid,
        "json_ld_errors": json_ld_errors,
        "json_ld_types": sorted(set(json_ld_types)),
        "visible_qa_present": visible_qa_present,
        "qa_headings": qa_headings[:5],
        "internal_links": internal_links,
    }


def _store_tech_evidence(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    website_url: str,
    payload: dict[str, Any],
    settings: Settings,
) -> uuid.UUID:
    raw_bytes = json.dumps(payload, default=str, separators=(",", ":")).encode("utf-8")
    storage = create_object_storage(settings)
    stored = storage.put_object(tenant_id=tenant_id, data=raw_bytes, content_type="application/json")
    ev_obj = db.scalar(
        select(EvidenceObject).where(
            EvidenceObject.tenant_id == tenant_id,
            EvidenceObject.object_key == stored.object_key,
        )
    )
    if ev_obj is None:
        ev_obj = EvidenceObject(
            tenant_id=tenant_id,
            object_key=stored.object_key,
            content_sha256=stored.content_sha256,
            content_type="application/json",
            byte_size=stored.byte_size,
            storage_backend=stored.storage_backend,
        )
        db.add(ev_obj)
        db.flush()

    ev_rec = EvidenceRecord(
        tenant_id=tenant_id,
        business_id=business_id,
        evidence_object_id=ev_obj.id,
        source_type="website_fetch",
        source_ref=website_url,
        content_sha256=stored.content_sha256,
        metadata_json={"website_url": website_url},
    )
    db.add(ev_rec)
    db.flush()
    return ev_rec.id


def run_technical_website_audit(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    website_url: str,
    settings: Settings,
    fetcher: SecureWebsiteFetcher | None = None,
    max_pages: int = 5,
) -> TechnicalAuditRun:
    """Crawl a business website safely and persist TechnicalAuditRun + TechnicalFindings."""
    active_fetcher = fetcher or SecureWebsiteFetcher(
        connect_timeout_seconds=settings.fetcher_connect_timeout_seconds,
        read_timeout_seconds=settings.fetcher_read_timeout_seconds,
        max_response_bytes=settings.fetcher_max_response_bytes,
        max_redirects=settings.fetcher_max_redirects,
        user_agent=settings.fetcher_user_agent,
    )

    biz_row = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    dynamic_keywords = set(IMPORTANT_PAGE_KEYWORDS)
    if biz_row is not None:
        ctx = build_business_context(biz_row)
        if ctx.trade_category:
            dynamic_keywords.add(ctx.trade_category.lower())
        for phrase in [*ctx.services, *ctx.products]:
            for word in phrase.lower().split():
                if len(word) >= 3:
                    dynamic_keywords.add(word)

    parsed = urlparse(website_url)
    base_origin = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = f"{base_origin}/robots.txt"
    sitemap_url = f"{base_origin}/sitemap.xml"

    findings_specs: list[dict[str, Any]] = []
    robots_present = False
    robots_status: int | None = None
    robots_txt: str | None = None
    bot_policies: dict[str, str] = dict.fromkeys(AI_BOT_USER_AGENTS, "unavailable")

    # 1. Fetch & parse robots.txt
    try:
        robots_ev = active_fetcher.fetch(robots_url, respect_robots=False)
        robots_status = robots_ev.status_code
        if robots_ev.status_code == 200 and robots_ev.body.strip():
            robots_present = True
            robots_txt = robots_ev.body.decode("utf-8", errors="replace")
            bot_policies = parse_robots_bot_policies(robots_txt, base_url=base_origin)
            findings_specs.append(
                {
                    "affected_url": robots_url,
                    "check_name": "robots_txt_presence",
                    "result_status": "pass",
                    "severity": "info",
                    "title": "robots.txt is accessible",
                    "detail": f"robots.txt returned HTTP 200 ({len(robots_txt)} bytes).",
                    "evidence_excerpt": robots_txt[:300],
                }
            )
            for bot, policy in bot_policies.items():
                if policy == "blocked":
                    extra = (
                        " (Google-Extended is separate from Googlebot search indexing)"
                        if bot == "Google-Extended"
                        else ""
                    )
                    findings_specs.append(
                        {
                            "affected_url": robots_url,
                            "check_name": f"robots_bot_{bot.lower().replace('-', '_')}",
                            "result_status": "warning",
                            "severity": "warning",
                            "title": f"{bot} is blocked in robots.txt",
                            "detail": f"robots.txt disallows {bot}{extra}.",
                            "evidence_excerpt": robots_txt[:300],
                        }
                    )
        else:
            bot_policies = dict.fromkeys(AI_BOT_USER_AGENTS, "missing_robots")
            findings_specs.append(
                {
                    "affected_url": robots_url,
                    "check_name": "robots_txt_presence",
                    "result_status": "warning",
                    "severity": "warning",
                    "title": "robots.txt missing or empty",
                    "detail": f"GET {robots_url} returned HTTP {robots_ev.status_code}.",
                    "evidence_excerpt": None,
                }
            )
    except (SSRFBlockedError, FetcherPolicyError) as exc:
        raise ValueError(f"Unsafe website URL blocked by SSRF policy: {exc}") from exc
    except httpx.HTTPError as exc:
        findings_specs.append(
            {
                "affected_url": robots_url,
                "check_name": "robots_txt_presence",
                "result_status": "fail",
                "severity": "error",
                "title": "robots.txt unreachable",
                "detail": f"Network error fetching robots.txt: {type(exc).__name__}",
                "evidence_excerpt": None,
            }
        )

    # 2. Check sitemap.xml
    sitemap_present = False
    try:
        sm_ev = active_fetcher.fetch(sitemap_url, respect_robots=False)
        sitemap_present = sm_ev.status_code == 200 and len(sm_ev.body.strip()) > 0
    except (SSRFBlockedError, FetcherPolicyError, httpx.HTTPError):
        sitemap_present = False

    if not sitemap_present:
        findings_specs.append(
            {
                "affected_url": sitemap_url,
                "check_name": "xml_sitemap",
                "result_status": "warning",
                "severity": "warning",
                "title": "XML sitemap not found at /sitemap.xml",
                "detail": "No accessible sitemap.xml detected at default path.",
                "evidence_excerpt": None,
            }
        )

    # 3. Crawl homepage + important same-origin pages (loop-safe)
    visited: set[str] = set()
    queue: list[str] = [website_url]
    pages_scanned = 0
    all_json_ld_types: set[str] = set()
    visible_qa_any = False
    important_pages: list[str] = []
    crawl_errors = 0

    while queue and pages_scanned < max_pages:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)

        try:
            page_ev = active_fetcher.fetch(current, respect_robots=False)
        except (SSRFBlockedError, FetcherPolicyError) as exc:
            crawl_errors += 1
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "page_fetch",
                    "result_status": "fail",
                    "severity": "error",
                    "title": "URL blocked by security policy",
                    "detail": str(exc),
                    "evidence_excerpt": None,
                }
            )
            continue
        except httpx.HTTPError as exc:
            crawl_errors += 1
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "page_fetch",
                    "result_status": "fail",
                    "severity": "error",
                    "title": "Page fetch failed",
                    "detail": f"Error fetching {current}: {type(exc).__name__}",
                    "evidence_excerpt": None,
                }
            )
            continue

        pages_scanned += 1
        if page_ev.status_code >= 400:
            crawl_errors += 1
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "http_status",
                    "result_status": "fail",
                    "severity": "error",
                    "title": f"HTTP {page_ev.status_code} returned",
                    "detail": f"Page {current} returned HTTP status {page_ev.status_code}.",
                    "evidence_excerpt": None,
                }
            )
            continue

        html = page_ev.body.decode("utf-8", errors="replace")
        signals = inspect_html_technical_signals(html, url=page_ev.final_url)
        all_json_ld_types.update(signals["json_ld_types"])
        if signals["visible_qa_present"]:
            visible_qa_any = True

        if not signals["title"]:
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "html_title",
                    "result_status": "warning",
                    "severity": "warning",
                    "title": "Missing <title> tag",
                    "detail": "Page has no <title> element.",
                    "evidence_excerpt": None,
                }
            )
        if not signals["meta_description"]:
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "meta_description",
                    "result_status": "warning",
                    "severity": "warning",
                    "title": "Missing meta description",
                    "detail": "Page has no meta description tag.",
                    "evidence_excerpt": None,
                }
            )
        if not signals["has_viewport"]:
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "mobile_viewport",
                    "result_status": "warning",
                    "severity": "warning",
                    "title": "Missing mobile viewport meta tag",
                    "detail": "No <meta name='viewport'> tag found.",
                    "evidence_excerpt": None,
                }
            )
        for err in signals["json_ld_errors"]:
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "json_ld_validation",
                    "result_status": "fail",
                    "severity": "error",
                    "title": "Invalid JSON-LD structured data",
                    "detail": err,
                    "evidence_excerpt": err,
                }
            )
        if signals["json_ld_blocks"] == 0 and pages_scanned == 1:
            findings_specs.append(
                {
                    "affected_url": current,
                    "check_name": "json_ld_presence",
                    "result_status": "warning",
                    "severity": "warning",
                    "title": "No JSON-LD structured data on homepage",
                    "detail": "Homepage has no application/ld+json structured data.",
                    "evidence_excerpt": None,
                }
            )

        for link in signals["internal_links"]:
            if any(kw in link.lower() for kw in dynamic_keywords) and link not in important_pages:
                important_pages.append(link)
            if link not in visited and link not in queue:
                queue.append(link)

    if not visible_qa_any:
        findings_specs.append(
            {
                "affected_url": website_url,
                "check_name": "visible_qa_content",
                "result_status": "warning",
                "severity": "warning",
                "title": "No visible Q&A / FAQ content detected",
                "detail": "Scanned pages had no question headings or FAQPage schema.",
                "evidence_excerpt": None,
            }
        )

    ev_id = _store_tech_evidence(
        db,
        tenant_id=tenant_id,
        business_id=business_id,
        website_url=website_url,
        payload={
            "website_url": website_url,
            "robots_status": robots_status,
            "bot_policies": bot_policies,
            "pages_scanned": pages_scanned,
            "json_ld_types": sorted(all_json_ld_types),
            "visible_qa_present": visible_qa_any,
        },
        settings=settings,
    )

    run_status = "completed" if crawl_errors == 0 else ("completed_with_errors" if pages_scanned > 0 else "failed")
    run = TechnicalAuditRun(
        tenant_id=tenant_id,
        business_id=business_id,
        website_url=website_url,
        status=run_status,
        pages_scanned=pages_scanned,
        robots_present=robots_present,
        robots_status_code=robots_status,
        bot_policies=bot_policies,
        sitemap_present=sitemap_present,
        json_ld_types=sorted(all_json_ld_types),
        visible_qa_present=visible_qa_any,
        important_pages=important_pages[:20],
        summary_json={
            "pages_scanned": pages_scanned,
            "findings_count": len(findings_specs),
            "error_count": sum(1 for f in findings_specs if f["severity"] == "error"),
            "warning_count": sum(1 for f in findings_specs if f["severity"] == "warning"),
        },
        evidence_record_id=ev_id,
        crawled_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()

    db.add_all(
        [
            TechnicalFinding(
                tenant_id=tenant_id,
                technical_audit_id=run.id,
                business_id=business_id,
                affected_url=f["affected_url"],
                check_name=f["check_name"],
                result_status=f["result_status"],
                severity=f["severity"],
                state="open",
                title=f["title"],
                detail=f["detail"],
                evidence_excerpt=f["evidence_excerpt"],
                evidence_record_id=ev_id,
            )
            for f in findings_specs
        ]
    )
    db.flush()
    return run
