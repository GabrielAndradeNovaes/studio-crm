from __future__ import annotations

import ipaddress
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request

from app.core.config import IPNetworkType, get_settings
from app.core.exceptions import RateLimitExceededError


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, *, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise RateLimitExceededError()
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def _parse_ip(raw_ip: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not raw_ip:
        return None
    try:
        return ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return None


def _is_trusted_proxy(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None,
    trusted_networks: list[IPNetworkType],
) -> bool:
    if ip_obj is None or not trusted_networks:
        return False
    return any(ip_obj in net for net in trusted_networks)


def get_client_ip(request: Request) -> str:
    """
    Extrai o IP real do cliente com proteção contra spoofing de cabeçalhos HTTP.
    `X-Forwarded-For` e `X-Real-IP` só são aceitos quando o peer direto da conexão TCP
    pertence explicitamente a `TRUSTED_PROXY_IPS`.
    """
    settings = get_settings()
    trusted_networks = settings.trusted_proxy_networks
    peer_host = request.client.host if request.client and request.client.host else None
    peer_ip = _parse_ip(peer_host)

    if _is_trusted_proxy(peer_ip, trusted_networks):
        xff = request.headers.get("x-forwarded-for")
        if xff:
            valid_hops: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
            for part in xff.split(","):
                parsed = _parse_ip(part)
                if parsed is not None:
                    valid_hops.append(parsed)

            # Percorre da direita para a esquerda retornando o primeiro IP fora da malha de proxies
            for hop in reversed(valid_hops):
                if not _is_trusted_proxy(hop, trusted_networks):
                    return str(hop)
            if valid_hops:
                return str(valid_hops[0])

        x_real_ip = _parse_ip(request.headers.get("x-real-ip"))
        if x_real_ip is not None:
            return str(x_real_ip)

    return peer_host or "unknown"


def rate_limit_auth(scope: str):
    async def _dependency(request: Request) -> None:
        settings = get_settings()
        client_ip = get_client_ip(request)
        key = f"{scope}:{client_ip}"
        rate_limiter.check(
            key,
            max_requests=settings.AUTH_RATE_LIMIT_REQUESTS,
            window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        )

    return _dependency
