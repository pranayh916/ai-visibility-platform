"""URL, DNS, and IP SSRF security policies for the website fetcher (P0-09)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlparse

ALLOWED_SCHEMES = frozenset({"http", "https"})
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "instance-data",
    }
)
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")


class SSRFBlockedError(ValueError):
    """Raised whenever a URL, hostname, IP, or redirect target violates SSRF policy."""


class FetcherPolicyError(ValueError):
    """Raised on content-type, size limit, or redirect-count violations."""


def is_ip_blocked(ip_str: str) -> bool:
    """Return True if an IPv4/IPv6 address is private, loopback, link-local, metadata, or reserved."""
    addr = ipaddress.ip_address(ip_str)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True
    if isinstance(addr, ipaddress.IPv4Address) and addr in CGNAT_NETWORK:
        return True
    return False


def default_dns_resolver(hostname: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_str = str(sockaddr[0])
        if ip_str not in ips:
            ips.append(ip_str)
    return ips


def validate_url_and_resolve(
    url: str,
    *,
    dns_resolver: Callable[[str, int], list[str]] = default_dns_resolver,
) -> tuple[str, list[str]]:
    """Validate URL scheme, hostname, and all resolved IP addresses against SSRF policy."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFBlockedError(f"Unsupported URL scheme: '{parsed.scheme}'. Only HTTP/HTTPS allowed.")
    if not parsed.hostname:
        raise SSRFBlockedError("URL must include a valid hostname.")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are not allowed.")

    hostname = parsed.hostname.lower().rstrip(".")
    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal/local hostname: '{hostname}'.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
        if is_ip_blocked(hostname):
            raise SSRFBlockedError(f"Blocked non-public IP address: '{hostname}'.")
        return url.strip(), [hostname]
    except ValueError as exc:
        if isinstance(exc, SSRFBlockedError):
            raise

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        resolved_ips = dns_resolver(hostname, port)
    except Exception as exc:
        raise SSRFBlockedError(f"DNS resolution failed for '{hostname}': {exc}") from exc

    if not resolved_ips:
        raise SSRFBlockedError(f"DNS resolution returned no addresses for '{hostname}'.")

    for ip_str in resolved_ips:
        if is_ip_blocked(ip_str):
            raise SSRFBlockedError(
                f"Hostname '{hostname}' resolved to blocked IP address '{ip_str}'."
            )

    return url.strip(), resolved_ips
