"""Secure website fetcher with SSRF protection, redirect re-validation, and size/timeout caps (P0-09)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from browser.policies import (
    FetcherPolicyError,
    SSRFBlockedError,
    default_dns_resolver,
    validate_url_and_resolve,
)

ALLOWED_RESPONSE_CONTENT_TYPES = frozenset(
    {
        "text/html",
        "text/plain",
        "application/xhtml+xml",
        "application/json",
        "application/ld+json",
        "application/xml",
        "text/xml",
    }
)


@dataclass(frozen=True)
class FetchEvidence:
    requested_url: str
    final_url: str
    status_code: int
    content_type: str
    fetched_at: datetime
    content_sha256: str
    byte_size: int
    body: bytes
    redirect_chain: list[str] = field(default_factory=list)
    resolved_ips: list[str] = field(default_factory=list)
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False


class SecureWebsiteFetcher:
    """Fetches user-supplied URLs safely without exposing internal networks or credentials."""

    def __init__(
        self,
        *,
        connect_timeout_seconds: float = 5.0,
        read_timeout_seconds: float = 15.0,
        max_response_bytes: int = 10 * 1024 * 1024,
        max_redirects: int = 5,
        user_agent: str = "AIVisibilityPlatformBot/0.1 (+https://example.com/bot)",
        dns_resolver: Callable[[str, int], list[str]] = default_dns_resolver,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.connect_timeout_seconds = connect_timeout_seconds
        self.read_timeout_seconds = read_timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.max_redirects = max_redirects
        self.user_agent = user_agent
        self.dns_resolver = dns_resolver
        self.transport = transport

    def _safe_headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,text/plain,application/json;q=0.9,*/*;q=0.1",
        }

    def fetch(
        self,
        url: str,
        *,
        respect_robots: bool = False,
        if_none_match: str | None = None,
        if_modified_since: str | None = None,
    ) -> FetchEvidence:
        current_url, resolved_ips = validate_url_and_resolve(url, dns_resolver=self.dns_resolver)
        redirect_chain: list[str] = []

        if respect_robots and not urlparse(current_url).path.endswith("/robots.txt"):
            if not self.is_allowed_by_robots(current_url):
                raise FetcherPolicyError(f"Fetching '{current_url}' is disallowed by robots.txt.")

        timeout = httpx.Timeout(
            connect=self.connect_timeout_seconds,
            read=self.read_timeout_seconds,
            write=self.connect_timeout_seconds,
            pool=self.connect_timeout_seconds,
        )

        req_headers = self._safe_headers()
        if if_none_match:
            req_headers["If-None-Match"] = if_none_match
        if if_modified_since:
            req_headers["If-Modified-Since"] = if_modified_since

        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=self.transport,
            headers=req_headers,
        ) as client:
            for _hop in range(self.max_redirects + 1):
                with client.stream("GET", current_url) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("location")
                        if not location:
                            raise FetcherPolicyError("Redirect response missing Location header.")
                        next_url = urljoin(current_url, location)
                        redirect_chain.append(current_url)
                        current_url, resolved_ips = validate_url_and_resolve(
                            next_url, dns_resolver=self.dns_resolver
                        )
                        continue

                    if resp.status_code == 304:
                        return FetchEvidence(
                            requested_url=url,
                            final_url=current_url,
                            status_code=304,
                            content_type="text/plain",
                            fetched_at=datetime.now(UTC),
                            content_sha256="",
                            byte_size=0,
                            body=b"",
                            redirect_chain=redirect_chain,
                            resolved_ips=resolved_ips,
                            etag=resp.headers.get("etag") or if_none_match,
                            last_modified=resp.headers.get("last-modified") or if_modified_since,
                            not_modified=True,
                        )

                    raw_ct = resp.headers.get("content-type", "text/plain")
                    normalized_ct = raw_ct.split(";")[0].strip().lower()
                    if normalized_ct not in ALLOWED_RESPONSE_CONTENT_TYPES:
                        raise FetcherPolicyError(
                            f"Disallowed response content-type: '{normalized_ct}'."
                        )

                    chunks: list[bytes] = []
                    total_bytes = 0
                    for chunk in resp.iter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > self.max_response_bytes:
                            raise FetcherPolicyError(
                                f"Response exceeded maximum size of {self.max_response_bytes} bytes."
                            )
                        chunks.append(chunk)

                    body = b"".join(chunks)
                    return FetchEvidence(
                        requested_url=url,
                        final_url=current_url,
                        status_code=resp.status_code,
                        content_type=normalized_ct,
                        fetched_at=datetime.now(UTC),
                        content_sha256=hashlib.sha256(body).hexdigest(),
                        byte_size=len(body),
                        body=body,
                        redirect_chain=redirect_chain,
                        resolved_ips=resolved_ips,
                        etag=resp.headers.get("etag"),
                        last_modified=resp.headers.get("last-modified"),
                        not_modified=False,
                    )

        raise FetcherPolicyError(f"Exceeded maximum redirects ({self.max_redirects}).")

    def is_allowed_by_robots(self, target_url: str) -> bool:
        parsed = urlparse(target_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            evidence = self.fetch(robots_url, respect_robots=False)
        except (SSRFBlockedError, FetcherPolicyError, httpx.HTTPError):
            return True
        if evidence.status_code >= 400:
            return True
        parser = RobotFileParser()
        parser.parse(evidence.body.decode("utf-8", errors="replace").splitlines())
        return parser.can_fetch(self.user_agent, target_url)
