"""
app/launch_hardening.py — Market-Launch Security Headers, Rate Limiting & SEO Utilities.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import threading
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse


class SlidingWindowRateLimiter:
    """Bounded thread-safe sliding-window rate limiter keyed by (client_ip, bucket)."""

    def __init__(self, max_buckets: int = 4096):
        self._lock = threading.Lock()
        self._max_buckets = max_buckets
        self._buckets: dict[tuple[str, str], tuple[deque[float], float]] = {}

    def _prune_stale(self, now: float) -> None:
        stale = [k for k, (q, window) in self._buckets.items() if not q or q[-1] <= now - window]
        for k in stale:
            self._buckets.pop(k, None)

    def check(self, key: tuple[str, str], max_requests: int, window_seconds: float) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._buckets) >= self._max_buckets and key not in self._buckets:
                self._prune_stale(now)
                if len(self._buckets) >= self._max_buckets:
                    # Never grow unbounded or evict an active abuse-control identity.
                    return False, max(1, int(window_seconds))
            entry = self._buckets.get(key)
            if entry is None:
                q: deque[float] = deque()
                self._buckets[key] = (q, window_seconds)
            else:
                q, _ = entry
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


GLOBAL_RATE_LIMITER = SlidingWindowRateLimiter()


_RATE_LIMIT_KEY = secrets.token_bytes(32)


def private_rate_limit_key(namespace: str, value: str) -> str:
    """Process-local keyed digest; never retain raw client or phone identifiers."""
    return hmac.new(_RATE_LIMIT_KEY, f"{namespace}:{value}".encode(), hashlib.sha256).hexdigest()


def resolve_client_ip(request: Request) -> str | None:
    """Use the ASGI peer (including only proxy handling configured by the server)."""
    if not request.client or not request.client.host:
        return None
    host = request.client.host
    # Starlette's in-process TestClient sentinel cannot originate from an IP peer.
    if host == "testclient":
        return private_rate_limit_key("peer", host)
    try:
        return private_rate_limit_key("peer", ipaddress.ip_address(host).compressed)
    except ValueError:
        return None


def check_auth_identity(phone: str) -> tuple[bool, int]:
    """Shared login/register identity budget, independent of caller IP."""
    if len(phone) != 10 or phone[0] not in "6789" or not phone.isascii() or not phone.isdigit():
        return False, 600
    return GLOBAL_RATE_LIMITER.check((private_rate_limit_key("identity", phone), "auth_identity"), 6, 600.0)


def rate_limit_rule_for_path(path: str, method: str = "POST") -> tuple[str, int, float] | None:
    if method == "GET":
        if path == "/api/v1/tts/synthesize":
            return ("tts", 45, 60.0)
        return None
    if method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    if path.startswith("/api/v1/auth/"):
        return ("auth", 45, 60.0)
    if path == "/api/v1/feedback":
        return ("feedback", 15, 60.0)
    if path == "/api/v1/translate":
        return ("translate", 120, 60.0)
    if path.startswith("/api/v1/voice/"):
        return ("voice", 60, 60.0)
    if path == "/api/v1/shc/ocr-upload":
        return ("ocr", 20, 60.0)
    if path.startswith("/api/v1/fpo/"):
        return ("fpo_write", 60, 60.0)
    return None


def parse_cors_config() -> tuple[list[str], bool]:
    raw = os.getenv("ALLOWED_ORIGINS", "*").strip()
    if not raw or raw == "*":
        return ["*"], False
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    return origins or ["*"], bool(origins)


def apply_security_headers(response, request: Request) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(self), microphone=(self)")
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


def build_robots_txt(base_url: str) -> str:
    clean_base = base_url.rstrip("/")
    return (
        f"User-agent: *\nAllow: /\nAllow: /fpo\nAllow: /organic\nDisallow: /api/\nSitemap: {clean_base}/sitemap.xml\n"
    )


def build_sitemap_xml(base_url: str) -> str:
    clean_base = base_url.rstrip("/")
    urls = [
        (f"{clean_base}/", "1.0", "daily"),
        (f"{clean_base}/fpo", "0.8", "daily"),
        (f"{clean_base}/organic", "0.8", "weekly"),
    ]
    items = "\n".join(
        f"  <url><loc>{loc}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
        for loc, prio, freq in urls
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{items}\n"
        "</urlset>\n"
    )


def rate_limit_exceeded_response(retry_after: int) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please wait a moment before trying again."},
        headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
    )
