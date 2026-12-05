"""
app/launch_hardening.py — Market-Launch Security Headers, Rate Limiting & SEO Utilities.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter keyed by (client_ip, bucket)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, key: tuple[str, str], max_requests: int, window_seconds: float) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._buckets[key]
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


def resolve_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_rule_for_path(path: str) -> tuple[str, int, float] | None:
    if path.startswith("/api/v1/auth/"):
        return ("auth", 45, 60.0)
    if path == "/api/v1/feedback":
        return ("feedback", 15, 60.0)
    if path == "/api/v1/translate":
        return ("translate", 120, 60.0)
    if path.startswith("/api/v1/voice/"):
        return ("voice", 60, 60.0)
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
    return f"User-agent: *\nAllow: /\nAllow: /organic\nDisallow: /api/\nSitemap: {clean_base}/sitemap.xml\n"


def build_sitemap_xml(base_url: str) -> str:
    clean_base = base_url.rstrip("/")
    urls = [
        (f"{clean_base}/", "1.0", "daily"),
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
        headers={"Retry-After": str(retry_after)},
    )
