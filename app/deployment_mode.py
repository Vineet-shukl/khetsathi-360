"""Safe production defaults; legacy FPO fixtures are local synthetic testing only."""

import os


def local_demo_mode() -> bool:
    mode = os.getenv("KHETSATHI_DEPLOYMENT_MODE", "production").strip().lower()
    database_url = os.getenv("DATABASE_URL", "").strip()
    return mode == "local_demo" and not database_url.startswith(("postgres://", "postgresql://"))


def sample_demo_enabled() -> bool:
    return os.getenv("KHETSATHI_ENABLE_SAMPLE_DEMO", "false").strip().lower() == "true"


def legacy_fpo_operations_enabled() -> bool:
    return local_demo_mode() and os.getenv("KHETSATHI_ENABLE_LEGACY_FPO", "false").strip().lower() == "true"


def _configured_demo_identity(prefix: str) -> tuple[str, str] | None:
    import re

    phone = os.getenv(f"KHETSATHI_{prefix}_PHONE", "").strip()
    pin = os.getenv(f"KHETSATHI_{prefix}_PIN", "").strip()
    if re.fullmatch(r"[6-9]\d{9}", phone) and re.fullmatch(r"\d{4,6}", pin):
        return phone, pin
    return None


def historical_demo_phones() -> set[str]:
    """Explicit operator-supplied reservations for historical synthetic identities."""
    return {value.strip() for value in os.getenv("KHETSATHI_RESERVED_DEMO_PHONES", "").split(",") if value.strip()}


def is_reserved_demo_phone(phone: str) -> bool:
    """Reserved historical identities remain reserved even when demo login is disabled."""
    return bool(phone) and phone in {
        os.getenv("KHETSATHI_SAMPLE_DEMO_PHONE", "").strip(),
        os.getenv("KHETSATHI_LEGACY_DEMO_PHONE", "").strip(),
        *historical_demo_phones(),
    }


def configured_demo_seed_accounts() -> list[tuple[str, str]]:
    """Opt-in synthetic seed identities supplied privately at deploy or in local tests."""
    if not sample_demo_enabled():
        return []
    accounts: list[tuple[str, str]] = []
    if local_demo_mode():
        legacy = _configured_demo_identity("LEGACY_DEMO")
        if legacy:
            accounts.append(legacy)
    sample = _configured_demo_identity("SAMPLE_DEMO")
    if sample and sample[0] not in historical_demo_phones() and not any(phone == sample[0] for phone, _ in accounts):
        accounts.append(sample)
    return accounts


def demo_login_allowed(phone: str) -> bool:
    return any(phone == configured_phone for configured_phone, _ in configured_demo_seed_accounts())


def email_feature_requested() -> bool:
    """An explicitly enabled deployment must not silently onboard without proof."""
    return os.getenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "false").strip().lower() == "true"
