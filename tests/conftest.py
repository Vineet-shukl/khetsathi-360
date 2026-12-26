"""The existing legacy FPO suites deliberately exercise synthetic local mode."""

import pytest
from synthetic_test_data import synthetic_phone, synthetic_pin


@pytest.fixture(autouse=True)
def explicit_local_demo_environment(monkeypatch):
    from app.launch_hardening import GLOBAL_RATE_LIMITER

    GLOBAL_RATE_LIMITER.reset()
    # The test suite must never inherit a production database connection.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "false")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("KHETSATHI_EMAIL_OTP_SECRET", raising=False)
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "local_demo")
    monkeypatch.setenv("KHETSATHI_ENABLE_SAMPLE_DEMO", "true")
    # Completely fictional local fixture accounts; production credentials are never checked in.
    monkeypatch.setenv("KHETSATHI_SAMPLE_DEMO_PHONE", synthetic_phone("sample-demo"))
    monkeypatch.setenv("KHETSATHI_SAMPLE_DEMO_PIN", synthetic_pin("sample-demo", 6))
    monkeypatch.setenv("KHETSATHI_LEGACY_DEMO_PHONE", synthetic_phone("legacy-demo"))
    monkeypatch.setenv("KHETSATHI_LEGACY_DEMO_PIN", synthetic_pin("legacy-demo", 6))
    monkeypatch.setenv("KHETSATHI_ENABLE_LEGACY_FPO", "true")
