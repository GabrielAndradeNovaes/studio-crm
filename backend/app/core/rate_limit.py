from __future__ import annotations

import ipaddress
import time
from collections import OrderedDict, deque
from datetime import timedelta
from threading import Lock

import sqlalchemy as sa
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import IPNetworkType, get_settings
from app.core.database import get_db
from app.core.exceptions import RateLimitExceededError
from app.core.timezone import utcnow

MAX_TRACKED_KEYS = 10_000
SWEEP_INTERVAL_SECONDS = 60.0


class SlidingWindowRateLimiter:
    def __init__(self, *, max_keys: int = MAX_TRACKED_KEYS) -> None:
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._max_keys = max_keys
        self._last_sweep = time.monotonic()
        self._last_pg_cleanup = 0.0
        self._lock = Lock()

    def _sweep_expired_locked(self, cutoff: float) -> None:
        empty_keys: list[str] = []
        for k, bucket in self._buckets.items():
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                empty_keys.append(k)
        for k in empty_keys:
            self._buckets.pop(k, None)

    def check(self, key: str, *, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if now - self._last_sweep >= SWEEP_INTERVAL_SECONDS:
                self._sweep_expired_locked(cutoff)
                self._last_sweep = now

            bucket = self._buckets.get(key)
            if bucket is not None:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    self._buckets.pop(key, None)
                    bucket = None

            if bucket is not None and len(bucket) >= max_requests:
                raise RateLimitExceededError()

            if bucket is None:
                while len(self._buckets) >= self._max_keys:
                    self._buckets.popitem(last=False)
                bucket = deque()
                self._buckets[key] = bucket
            else:
                self._buckets.move_to_end(key)

            bucket.append(now)

    async def check_postgres(
        self,
        session: AsyncSession,
        key: str,
        *,
        max_requests: int,
        window_seconds: int,
    ) -> None:
        from app.domains.core.auth.models import RateLimitHit

        now_utc = utcnow()
        cutoff_utc = now_utc - timedelta(seconds=window_seconds)
        now_mono = time.monotonic()

        should_cleanup = False
        with self._lock:
            if now_mono - self._last_pg_cleanup >= SWEEP_INTERVAL_SECONDS:
                self._last_pg_cleanup = now_mono
                should_cleanup = True

        if should_cleanup:
            cleanup_cutoff = now_utc - timedelta(seconds=max(window_seconds * 2, 300))
            await session.execute(
                sa.delete(RateLimitHit).where(RateLimitHit.hit_at <= cleanup_cutoff)
            )

        recent_count = int(
            (
                await session.execute(
                    sa.select(sa.func.count(RateLimitHit.id)).where(
                        RateLimitHit.bucket_key == key,
                        RateLimitHit.hit_at > cutoff_utc,
                    )
                )
            ).scalar_one()
        )
        if recent_count >= max_requests:
            if should_cleanup:
                await session.commit()
            raise RateLimitExceededError()

        session.add(RateLimitHit(bucket_key=key[:180], hit_at=now_utc))
        await session.commit()

    @property
    def tracked_keys_count(self) -> int:
        with self._lock:
            return len(self._buckets)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._last_pg_cleanup = 0.0


rate_limiter = SlidingWindowRateLimiter()


def _parse_ip(
    raw_ip: str | None,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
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
    peer_host = (
        request.client.host if request.client and request.client.host else None
    )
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
    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        settings = get_settings()
        client_ip = get_client_ip(request)
        key = f"{scope}:{client_ip}"
        if settings.RATE_LIMIT_BACKEND == "postgres":
            await rate_limiter.check_postgres(
                db,
                key,
                max_requests=settings.AUTH_RATE_LIMIT_REQUESTS,
                window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
            )
        else:
            rate_limiter.check(
                key,
                max_requests=settings.AUTH_RATE_LIMIT_REQUESTS,
                window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
            )

    return _dependency
