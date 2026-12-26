"""Generate disposable test-only identities without publishing credentials."""

import secrets
from functools import cache

_used_phones: set[str] = set()
_used_pins: dict[int, set[str]] = {}


@cache
def synthetic_phone(label: str) -> str:
    while True:
        value = f"9{secrets.randbelow(10**9):09d}"
        if value not in _used_phones:
            _used_phones.add(value)
            return value


@cache
def synthetic_pin(label: str, digits: int = 6) -> str:
    used = _used_pins.setdefault(digits, set())
    while True:
        value = f"{secrets.randbelow(10**digits):0{digits}d}"
        if value not in used:
            if digits == 6:
                from app.farmer_auth_service import suitable_new_pin

                if not suitable_new_pin(value):
                    continue
            used.add(value)
            return value


@cache
def synthetic_secret(label: str) -> str:
    return secrets.token_urlsafe(24)
