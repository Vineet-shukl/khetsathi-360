"""Opt-in email ownership verification and recovery for the existing farmer auth.

Only verified mailbox possession is asserted. A mobile number remains an
unverified account identifier. The service never stores or logs plaintext codes.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

import httpx
from pydantic import BaseModel, Field, field_validator

from app.contracts import FarmerAuthResponse, FarmerLoginRequest, SupportedLang
from app.db import DbConnection
from app.deployment_mode import email_feature_requested, is_reserved_demo_phone
from app.farmer_auth_service import FarmerAuthStore, _hash_pin, _hash_token, _verify_pin, suitable_new_pin

logger = logging.getLogger(__name__)
_CHALLENGE_SECONDS = 600
_ATTEMPTS = 5
_MAX_DAY_SENDS = 80
_MAX_MONTH_SENDS = 2400
_IDENTITY_HOUR_SENDS = 3
_IDENTITY_DAY_SENDS = 5
_RESEND_SECONDS = 60
_MONTH_SECONDS = 31 * 86400
_EMAIL_RE = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@[A-Za-z0-9.-]+")
Purpose = Literal["register", "reset", "enroll"]
_GENERIC_REQUEST_MESSAGE = "If this request is eligible, a verification code will be sent."
_GENERIC_FAILURE = "The verification request is invalid or expired. Request another code if needed."


def normalize_email(value: str) -> str:
    address = value.strip().lower()
    if not address.isascii() or len(address) > 254 or not _EMAIL_RE.fullmatch(address):
        raise ValueError("Enter a valid email address.")
    local, domain = address.rsplit("@", 1)
    if len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("Enter a valid email address.")
    labels = domain.split(".")
    if len(labels) < 2 or any(
        not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in labels
    ):
        raise ValueError("Enter a valid email address.")
    return address


@dataclass(frozen=True, repr=False)
class EmailSettings:
    api_key: str
    sender: str
    secret: bytes


def configured_email_settings() -> EmailSettings | None:
    if not email_feature_requested():
        return None
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    raw_secret = os.getenv("KHETSATHI_EMAIL_OTP_SECRET", "").strip()
    try:
        sender = normalize_email(os.getenv("KHETSATHI_EMAIL_FROM", ""))
        key = bytes.fromhex(raw_secret)
        if not api_key.startswith("re_") or len(key) != 32 or len(set(key)) < 16:
            return None
    except ValueError:
        return None
    return EmailSettings(api_key, sender, key)


class EmailAddressRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: SupportedLang = "en"

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return normalize_email(value)


class PublicChallengeRequest(EmailAddressRequest):
    phone: str = Field(pattern=r"^[6-9][0-9]{9}$")
    purpose: Literal["register", "reset"]


class EnrollChallengeRequest(EmailAddressRequest):
    current_pin: str = Field(pattern=r"^[0-9]{4,6}$")


class EmailProof(EmailAddressRequest):
    challenge_id: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code: str = Field(pattern=r"^[0-9]{8}$")


class VerifiedRegistrationRequest(FarmerLoginRequest, EmailProof):
    mode: Literal["register"] = "register"


class ResetPinRequest(EmailProof):
    phone: str = Field(pattern=r"^[6-9][0-9]{9}$")
    new_pin: str = Field(pattern=r"^[0-9]{6}$")


class EnrollConfirmRequest(EmailProof):
    current_pin: str = Field(pattern=r"^[0-9]{4,6}$")


class ChallengeResponse(BaseModel):
    challenge_id: str
    message: str = _GENERIC_REQUEST_MESSAGE


class EmailRecoveryError(ValueError):
    """Sanitized error; never embed an address, phone, code, or provider response."""


@dataclass(frozen=True, repr=False)
class Delivery:
    challenge_id: str
    email: str
    code: str
    lang: str


# Keep email codes out of links and URLs; short localized text is accessible on
# weak networks and does not need remote translation of private information.
_EMAIL_MESSAGES = {
    "en": ("Your KhetSathi verification code", "Enter this code in KhetSathi within 10 minutes. Do not share it."),
    "hi": ("आपका खेतसाथी सत्यापन कोड", "यह कोड 10 मिनट के भीतर खेतसाथी में डालें। इसे किसी से साझा न करें।"),
    "mr": ("तुमचा खेतसाथी पडताळणी कोड", "हा कोड 10 मिनिटांत खेतसाथीमध्ये टाका. तो कोणालाही सांगू नका."),
    "pa": ("ਤੁਹਾਡਾ ਖੇਤਸਾਥੀ ਪੁਸ਼ਟੀ ਕੋਡ", "ਇਹ ਕੋਡ 10 ਮਿੰਟਾਂ ਵਿੱਚ ਖੇਤਸਾਥੀ ਵਿੱਚ ਭਰੋ। ਕਿਸੇ ਨਾਲ ਸਾਂਝਾ ਨਾ ਕਰੋ।"),
    "bn": ("আপনার ক্ষেতসাথী যাচাইকরণ কোড", "10 মিনিটের মধ্যে ক্ষেতসাথীতে এই কোডটি লিখুন। কাউকে দেবেন না।"),
    "gu": ("તમારો ખેતસાથી ચકાસણી કોડ", "10 મિનિટમાં ખેતસાથીમાં આ કોડ દાખલ કરો. કોઈ સાથે શેર કરશો નહીં."),
    "kn": ("ನಿಮ್ಮ ಖೇತ್‌ಸಾಥಿ ಪರಿಶೀಲನಾ ಕೋಡ್", "10 ನಿಮಿಷಗಳೊಳಗೆ ಖೇತ್‌ಸಾಥಿಯಲ್ಲಿ ಈ ಕೋಡ್ ನಮೂದಿಸಿ. ಯಾರೊಂದಿಗೂ ಹಂಚಿಕೊಳ್ಳಬೇಡಿ."),
    "ta": ("உங்கள் கேத்சாதி சரிபார்ப்புக் குறியீடு", "10 நிமிடங்களுக்குள் கேத்சாதியில் இந்தக் குறியீட்டை உள்ளிடவும். யாரிடமும் பகிர வேண்டாம்."),
    "te": ("మీ ఖేత్‌సాథీ ధ్రువీకరణ కోడ్", "10 నిమిషాల్లో ఖేత్‌సాథీలో ఈ కోడ్ నమోదు చేయండి. ఎవరితోనూ పంచుకోవద్దు."),
    "ml": ("നിങ്ങളുടെ ഖേത്‌സാഥി സ്ഥിരീകരണ കോഡ്", "10 മിനിറ്റിനകം ഖേത്‌സാഥിയിൽ ഈ കോഡ് നൽകുക. ആരുമായും പങ്കിടരുത്."),
}


class ResendMailer:
    """One HTTPS request; no automatic retries or provider-response logging."""

    def __init__(self, settings: EmailSettings):
        self.settings = settings

    def __call__(self, delivery: Delivery) -> bool:
        subject, instructions = _EMAIL_MESSAGES.get(delivery.lang, _EMAIL_MESSAGES["en"])
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": "Bearer " + self.settings.api_key,
                    "Idempotency-Key": hashlib.sha256(delivery.challenge_id.encode()).hexdigest(),
                },
                json={
                    "from": "KhetSathi <" + self.settings.sender + ">",
                    "to": [delivery.email],
                    "subject": subject,
                    "text": delivery.code + "\n\n" + instructions,
                },
                timeout=8.0,
                follow_redirects=False,
            )
            return 200 <= response.status_code < 300
        except httpx.HTTPError:
            return False


class EmailRecoveryService:
    """Shared SQL transaction domain with farmer account/session records.

    The singleton lock row serializes short reservations and mutations across
    processes. No database transaction stays open while calling the provider.
    A rolling 24-hour and 31-day budget is charged *before* each delivery
    attempt; even uncertain errors and crashes consume a slot.
    """

    def __init__(
        self,
        store: FarmerAuthStore,
        settings: EmailSettings,
        mailer: Callable[[Delivery], bool] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.store = store
        self.settings = settings
        self.mailer = mailer or ResendMailer(settings)
        self.clock = clock

    @staticmethod
    def _lock(conn: DbConnection) -> None:
        if conn.backend == "sqlite":
            conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE farmer_email_budget_lock SET marker = marker WHERE id = 1")

    def _digest(self, *values: str) -> str:
        # Length-safe framing; all user-supplied strings are bounded.
        framed = b"".join(len(v.encode()).to_bytes(4, "big") + v.encode() for v in values)
        return hmac.new(self.settings.secret, framed, hashlib.sha256).hexdigest()

    def _identity(self, phone: str, email: str) -> tuple[str, str]:
        return self._digest("phone", phone), self._digest("email", email)

    @staticmethod
    def _challenge_key(raw_id: str) -> str:
        return hashlib.sha256(raw_id.encode()).hexdigest()

    def _code_hash(self, raw_id: str, code: str, purpose: str, phone_hash: str, email_hash: str) -> str:
        return self._digest("code", raw_id, code, purpose, phone_hash, email_hash)

    @staticmethod
    def _get_email(conn: DbConnection, farmer_id: int) -> str | None:
        row = conn.fetchone("SELECT email FROM farmer_verified_emails WHERE farmer_id = ?", (farmer_id,))
        return row["email"] if row else None

    def _active_farmer(self, conn: DbConnection, raw_token: str, current_pin: str) -> dict | None:
        # All sensitive enrollment paths require current PIN, not merely a bearer.
        suffix = " FOR UPDATE OF f" if conn.backend == "postgres" else ""
        row = conn.fetchone(
            "SELECT f.* FROM farmer_profiles f JOIN farmer_sessions s ON s.farmer_id=f.id "
            "WHERE s.token_hash=? AND s.expires_at>?" + suffix,
            (_hash_token(raw_token), datetime.now(timezone.utc).isoformat()),
        )
        if row is None or row.get("role") != "farmer" or self.store._is_demo_row(row):
            return None
        # Durable current-PIN attempt budget, independent of IP or session.
        fid = int(row["id"])
        now = int(self.clock())
        counter = conn.fetchone(
            "SELECT window_start,attempts FROM farmer_email_reauth_attempts WHERE farmer_id=?", (fid,)
        )
        if counter and counter["window_start"] > now - 600 and counter["attempts"] >= 6:
            return None
        if not counter or counter["window_start"] <= now - 600:
            conn.execute(
                "INSERT INTO farmer_email_reauth_attempts (farmer_id,window_start,attempts) VALUES (?,?,1) "
                "ON CONFLICT (farmer_id) DO UPDATE SET window_start=excluded.window_start,attempts=1",
                (fid, now),
            )
        else:
            conn.execute("UPDATE farmer_email_reauth_attempts SET attempts=attempts+1 WHERE farmer_id=?", (fid,))
        return row if _verify_pin(current_pin, row["pin_salt"], row["pin_hash"]) else None

    def status(self, farmer_id: int) -> bool:
        with self.store._connect() as conn:
            return self._get_email(conn, farmer_id) is not None

    def _reserve(
        self,
        conn: DbConnection,
        raw_id: str,
        purpose: Purpose,
        phone: str,
        email: str,
        farmer_id: int | None,
        lang: str,
    ) -> Delivery | None:
        now = int(self.clock())
        ph, eh = self._identity(phone, email)
        conn.execute("DELETE FROM farmer_email_challenges WHERE created_at <= ?", (now - _MONTH_SECONDS,))
        global_count = conn.fetchone(
            "SELECT COUNT(*) AS n, COALESCE(SUM(CASE WHEN created_at > ? THEN 1 ELSE 0 END),0) AS daily "
            "FROM farmer_email_challenges",
            (now - 86400,),
        )
        if global_count["n"] >= _MAX_MONTH_SENDS or global_count["daily"] >= _MAX_DAY_SENDS:
            return None
        for field, digest in (("phone_key", ph), ("email_key", eh)):
            counts = conn.fetchone(
                f"SELECT COUNT(*) AS daily, COALESCE(SUM(CASE WHEN created_at > ? THEN 1 ELSE 0 END),0) AS hourly, "
                f"MAX(created_at) AS last FROM farmer_email_challenges WHERE {field}=? AND created_at>?",
                (now - 3600, digest, now - 86400),
            )
            if (
                counts["daily"] >= _IDENTITY_DAY_SENDS
                or counts["hourly"] >= _IDENTITY_HOUR_SENDS
                or (counts["last"] is not None and now - counts["last"] < _RESEND_SECONDS)
            ):
                return None
        code = f"{secrets.randbelow(100_000_000):08d}"
        # Only a resend to the same exact account/purpose/address invalidates an
        # older challenge; a different email cannot invalidate another inbox.
        conn.execute(
            "UPDATE farmer_email_challenges SET consumed=1 WHERE purpose=? AND phone_key=? AND email_key=? AND consumed=0",
            (purpose, ph, eh),
        )
        conn.execute(
            "INSERT INTO farmer_email_challenges (id,purpose,phone_key,email_key,farmer_id,code_hash,created_at,"
            "expires_at,attempts,consumed,sent) VALUES (?,?,?,?,?,?,?,?,0,0,0)",
            (
                self._challenge_key(raw_id),
                purpose,
                ph,
                eh,
                farmer_id,
                self._code_hash(raw_id, code, purpose, ph, eh),
                now,
                now + _CHALLENGE_SECONDS,
            ),
        )
        return Delivery(raw_id, email, code, lang)

    def request_public(self, req: PublicChallengeRequest) -> tuple[ChallengeResponse, Delivery | None]:
        raw_id = secrets.token_urlsafe(32)
        response = ChallengeResponse(challenge_id=raw_id)
        with self.store._connect() as conn:
            self._lock(conn)
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone=?", (req.phone,))
            if is_reserved_demo_phone(req.phone):
                return response, None
            if req.purpose == "register":
                if row or conn.fetchone("SELECT farmer_id FROM farmer_verified_emails WHERE email=?", (req.email,)):
                    return response, None
                farmer_id = None
            else:
                if not row or self.store._is_demo_row(row) or row["role"] != "farmer":
                    return response, None
                farmer_id = int(row["id"])
                if self._get_email(conn, farmer_id) != req.email:
                    return response, None
            return response, self._reserve(
                conn, raw_id, req.purpose, req.phone, req.email, farmer_id, req.preferred_language
            )

    def request_enrollment(self, req: EnrollChallengeRequest, token: str) -> tuple[ChallengeResponse, Delivery | None]:
        raw_id = secrets.token_urlsafe(32)
        response = ChallengeResponse(challenge_id=raw_id)
        with self.store._connect() as conn:
            self._lock(conn)
            row = self._active_farmer(conn, token, req.current_pin)
            if (
                not row
                or self._get_email(conn, int(row["id"])) is not None
                or conn.fetchone("SELECT farmer_id FROM farmer_verified_emails WHERE email=?", (req.email,))
            ):
                return response, None
            return response, self._reserve(
                conn, raw_id, "enroll", row["phone"], req.email, int(row["id"]), req.preferred_language
            )

    def deliver(self, delivery: Delivery | None) -> None:
        if delivery is None:
            return
        try:
            delivered = self.mailer(delivery)
        except Exception:
            delivered = False
        if not delivered:
            # Never log the provider response; it can contain private data.
            logger.warning("Email verification delivery was not confirmed.")
            return
        try:
            with self.store._connect() as conn:
                self._lock(conn)
                conn.execute(
                    "UPDATE farmer_email_challenges SET sent=1 WHERE id=? AND consumed=0 AND expires_at>?",
                    (self._challenge_key(delivery.challenge_id), int(self.clock())),
                )
        except Exception:
            logger.warning("Email verification delivery state could not be confirmed.")

    def _consume(
        self,
        conn: DbConnection,
        proof: EmailProof,
        purpose: Purpose,
        phone: str,
        farmer_id: int | None,
    ) -> bool:
        ph, eh = self._identity(phone, proof.email)
        row = conn.fetchone(
            "SELECT * FROM farmer_email_challenges WHERE id=?", (self._challenge_key(proof.challenge_id),)
        )
        if (
            not row
            or row["purpose"] != purpose
            or row["farmer_id"] != farmer_id
            or not hmac.compare_digest(row["phone_key"], ph)
            or not hmac.compare_digest(row["email_key"], eh)
            or row["expires_at"] <= int(self.clock())
            or row["attempts"] >= _ATTEMPTS
            or row["consumed"]
            or not row["sent"]
        ):
            return False
        valid = hmac.compare_digest(row["code_hash"], self._code_hash(proof.challenge_id, proof.code, purpose, ph, eh))
        conn.execute(
            "UPDATE farmer_email_challenges SET attempts=attempts+1, consumed=? WHERE id=?",
            (int(valid or row["attempts"] + 1 >= _ATTEMPTS), row["id"]),
        )
        return valid

    def complete_registration(self, req: VerifiedRegistrationRequest) -> FarmerAuthResponse:
        if not suitable_new_pin(req.pin):
            raise EmailRecoveryError("Choose a six-digit PIN that is not repeated or sequential.")
        result = None
        with self.store._connect() as conn:
            self._lock(conn)
            if (
                not is_reserved_demo_phone(req.phone)
                and not conn.fetchone("SELECT id FROM farmer_profiles WHERE phone=?", (req.phone,))
                and not conn.fetchone("SELECT farmer_id FROM farmer_verified_emails WHERE email=?", (req.email,))
                and self._consume(conn, req, "register", req.phone, None)
            ):
                result = self.store._register_on_connection(conn, req)
                conn.execute(
                    "INSERT INTO farmer_verified_emails (farmer_id,email,verified_at) VALUES (?,?,?)",
                    (result.profile.id, req.email, int(self.clock())),
                )
        if result is None:
            raise EmailRecoveryError(_GENERIC_FAILURE)
        return result

    def complete_enrollment(self, req: EnrollConfirmRequest, token: str) -> None:
        success = False
        with self.store._connect() as conn:
            self._lock(conn)
            row = self._active_farmer(conn, token, req.current_pin)
            if (
                row
                and self._get_email(conn, int(row["id"])) is None
                and not conn.fetchone("SELECT farmer_id FROM farmer_verified_emails WHERE email=?", (req.email,))
                and self._consume(conn, req, "enroll", row["phone"], int(row["id"]))
            ):
                conn.execute(
                    "INSERT INTO farmer_verified_emails (farmer_id,email,verified_at) VALUES (?,?,?)",
                    (int(row["id"]), req.email, int(self.clock())),
                )
                success = True
        if not success:
            raise EmailRecoveryError(_GENERIC_FAILURE)

    def reset_pin(self, req: ResetPinRequest) -> None:
        if not suitable_new_pin(req.new_pin):
            raise EmailRecoveryError("Choose a six-digit PIN that is not repeated or sequential.")
        success = False
        with self.store._connect() as conn:
            self._lock(conn)
            suffix = " FOR UPDATE" if conn.backend == "postgres" else ""
            row = conn.fetchone("SELECT * FROM farmer_profiles WHERE phone=?" + suffix, (req.phone,))
            if (
                row
                and not self.store._is_demo_row(row)
                and row["role"] == "farmer"
                and self._get_email(conn, int(row["id"])) == req.email
                and self._consume(conn, req, "reset", req.phone, int(row["id"]))
            ):
                farmer_id = int(row["id"])
                salt, pin_hash = _hash_pin(req.new_pin)
                conn.execute("UPDATE farmer_profiles SET pin_salt=?,pin_hash=? WHERE id=?", (salt, pin_hash, farmer_id))
                conn.execute("DELETE FROM farmer_sessions WHERE farmer_id=?", (farmer_id,))
                conn.execute("UPDATE farmer_email_challenges SET consumed=1 WHERE farmer_id=?", (farmer_id,))
                success = True
        if not success:
            raise EmailRecoveryError(_GENERIC_FAILURE)
