"""Comprehensive SSRF and website fetcher security tests (P0-09)."""

from __future__ import annotations

import httpx
import pytest

from browser.fetcher import SecureWebsiteFetcher
from browser.policies import FetcherPolicyError, SSRFBlockedError


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://localhost/admin",
        "http://127.0.0.1:8000/secret",
        "http://[::1]/secret",
        "http://10.0.0.1/internal",
        "http://172.16.0.5/internal",
        "http://192.168.1.1/router",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://[fc00::1]/private-v6",
        "http://[fe80::1]/link-local-v6",
        "http://[::ffff:127.0.0.1]/mapped-loopback",
        "file:///etc/passwd",
        "ftp://example.com/file.txt",
        "gopher://example.com:70/",
        "http://user:pass@example.com/",
    ],
)
def test_ssrf_blocks_dangerous_urls_and_schemes(blocked_url: str) -> None:
    fetcher = SecureWebsiteFetcher(dns_resolver=_public_dns)
    with pytest.raises(SSRFBlockedError):
        fetcher.fetch(blocked_url)


def test_ssrf_blocks_dns_resolving_to_private_ip() -> None:
    fetcher = SecureWebsiteFetcher(dns_resolver=lambda _h, _p: ["10.20.30.40"])
    with pytest.raises(SSRFBlockedError, match="resolved to blocked IP"):
        fetcher.fetch("https://rebind.example.com/")


def test_ssrf_blocks_dns_resolution_failure() -> None:
    def _fail_dns(_h: str, _p: int) -> list[str]:
        raise OSError("NXDOMAIN")

    fetcher = SecureWebsiteFetcher(dns_resolver=_fail_dns)
    with pytest.raises(SSRFBlockedError, match="DNS resolution failed"):
        fetcher.fetch("https://nonexistent.example.invalid/")


def test_ssrf_blocks_redirect_to_internal_ip() -> None:
    def _handler(req: httpx.Request) -> httpx.Response:
        if str(req.url) == "https://public.example.com/start":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="should never reach")

    fetcher = SecureWebsiteFetcher(
        dns_resolver=_public_dns,
        transport=httpx.MockTransport(_handler),
    )
    with pytest.raises(SSRFBlockedError):
        fetcher.fetch("https://public.example.com/start")


def test_fetcher_enforces_max_response_size_and_timeout() -> None:
    oversized_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, headers={"content-type": "text/html"}, content=b"A" * 2048)
    )
    fetcher = SecureWebsiteFetcher(
        max_response_bytes=1024,
        dns_resolver=_public_dns,
        transport=oversized_transport,
    )
    with pytest.raises(FetcherPolicyError, match="exceeded maximum size"):
        fetcher.fetch("https://public.example.com/huge")

    def _timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("read timed out")

    timeout_fetcher = SecureWebsiteFetcher(
        dns_resolver=_public_dns,
        transport=httpx.MockTransport(_timeout_handler),
    )
    with pytest.raises(httpx.ReadTimeout):
        timeout_fetcher.fetch("https://public.example.com/slow")


def test_fetcher_succeeds_for_public_url_and_records_evidence() -> None:
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<html><body>Hello Dayton</body></html>",
        )
    )
    fetcher = SecureWebsiteFetcher(dns_resolver=_public_dns, transport=transport)
    ev = fetcher.fetch("https://public.example.com/")
    assert ev.status_code == 200
    assert ev.content_type == "text/html"
    assert ev.byte_size == len(b"<html><body>Hello Dayton</body></html>")
    assert len(ev.content_sha256) == 64
