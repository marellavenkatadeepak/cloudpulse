"""SSRF protections for user-submitted monitor targets.

The checker never trusts a URL. Every hop is validated, hostnames are resolved,
and every resolved address must be public. Redirects are followed manually so a
public URL cannot bounce the agent into a private network.

Known residual risk: DNS can change between validation and connection (DNS
rebinding). A hardened deployment would pin the validated address in a custom
transport; this project documents the limitation because it targets a portfolio
deployment rather than an internal network agent.
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata",
    "metadata.google.internal",
    "instance-data",
}
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".lan", ".corp", ".localdomain")

_BLOCKED_NETWORKS = [
    ipaddress.ip_network(network)
    for network in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
        "2001:db8::/32",
    )
]


class SSRFError(ValueError):
    """Raised when a target is unsafe or cannot be resolved."""


@dataclass(frozen=True)
class Target:
    url: str
    scheme: str
    hostname: str
    port: int
    addresses: tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]


def _is_blocked(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        if _is_blocked(address.ipv4_mapped):
            return True
    if address.is_private or address.is_loopback or address.is_link_local:
        return True
    if address.is_multicast or address.is_reserved or address.is_unspecified:
        return True
    return any(address in network for network in _BLOCKED_NETWORKS if network.version == address.version)


def resolve_host(hostname: str, port: int) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]:
    """Resolve a hostname to unique addresses. Tests monkeypatch this function."""
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFError(f"Could not resolve hostname '{hostname}'") from exc
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise SSRFError(f"Could not resolve hostname '{hostname}'")
    return tuple(addresses)


def validate_url(url: str) -> Target:
    """Validate scheme, credentials, hostname and resolved addresses."""
    if not url or len(url) > 2048:
        raise SSRFError("URL is empty or too long")
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise SSRFError("URL is malformed") from exc

    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SSRFError("Only http and https URLs are supported")
    if parts.username or parts.password:
        raise SSRFError("URLs containing embedded credentials are not allowed")
    if not parts.hostname:
        raise SSRFError("URL must include a hostname")
    if "%" in parts.hostname:
        raise SSRFError("Scoped IPv6 addresses are not allowed")

    hostname = parts.hostname.lower().rstrip(".")
    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_SUFFIXES):
        raise SSRFError("Local and metadata hostnames are not allowed")

    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SSRFError("URL contains an invalid port") from exc

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None

    addresses = (literal,) if literal is not None else resolve_host(hostname, port)
    if any(_is_blocked(address) for address in addresses):
        raise SSRFError("Target resolves to a private, loopback or reserved address")

    return Target(url=url, scheme=scheme, hostname=hostname, port=port, addresses=addresses)
