"""Trusted proxy client IP extraction and IPv4/IPv6 normalization."""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence

from fastapi import Request

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def parse_trusted_networks(entries: Sequence[str]) -> tuple[IPNetwork, ...]:
    """Parse IP addresses or CIDR ranges into normalized network objects."""
    networks: list[IPNetwork] = []
    for raw in entries:
        item = raw.strip()
        if not item:
            continue
        networks.append(ipaddress.ip_network(item, strict=False))
    return tuple(networks)


def normalize_ip(raw_ip: str | None) -> str:
    """Normalize IPv4/IPv6 addresses (unwrapping IPv4-mapped IPv6 addresses)."""
    if not raw_ip:
        return "0.0.0.0"
    candidate = raw_ip.strip()
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    try:
        addr: IPAddress = ipaddress.ip_address(candidate)
    except ValueError:
        return "0.0.0.0"
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return str(addr.ipv4_mapped)
    return addr.compressed


def is_trusted_proxy(peer_ip: str | None, trusted_networks: Sequence[IPNetwork]) -> bool:
    """Return True if the direct TCP peer IP belongs to a trusted proxy network."""
    if not peer_ip or not trusted_networks:
        return False
    normalized = normalize_ip(peer_ip)
    try:
        addr = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return any(addr in net for net in trusted_networks)


def extract_client_ip(request: Request, trusted_networks: Sequence[IPNetwork]) -> str:
    """Extract the authoritative client IP without blindly trusting forwarding headers.

    Only reads `X-Real-IP` or the rightmost untrusted hop in `X-Forwarded-For` when the
    immediate connecting peer belongs to `trusted_networks`.
    """
    peer_host = request.client.host if request.client else None
    peer_ip = normalize_ip(peer_host)

    if not is_trusted_proxy(peer_ip, trusted_networks):
        return peer_ip

    # Prefer X-Real-IP when set by our Nginx proxy (which overwrites client-supplied values).
    x_real_ip = request.headers.get("x-real-ip")
    if x_real_ip:
        candidate = x_real_ip.strip()
        try:
            ipaddress.ip_address(candidate)
            return normalize_ip(candidate)
        except ValueError:
            pass

    x_forwarded_for = request.headers.get("x-forwarded-for")
    if x_forwarded_for:
        hops = [h.strip() for h in x_forwarded_for.split(",") if h.strip()]
        # Walk from right to left to find the first non-trusted hop (prevents left-side spoofing).
        for hop in reversed(hops):
            try:
                parsed = ipaddress.ip_address(hop)
            except ValueError:
                continue
            normalized_hop = normalize_ip(str(parsed))
            if not is_trusted_proxy(normalized_hop, trusted_networks):
                return normalized_hop
        if hops:
            return normalize_ip(hops[0])

    return peer_ip
