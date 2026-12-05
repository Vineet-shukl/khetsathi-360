"""
app/voice_asr_service.py — Multi-Provider Domain-Biased Indian Agri Speech-to-Text Cascade.

Wispr-Flow Inspired Cascade:
  1. Sarvam AI Speech-to-Text (`saaras:v3`, native Hinglish/Indic accuracy)
  2. Groq Whisper-Large-V3-Turbo (`whisper-large-v3-turbo` with Agri Context Dictionary `prompt`)
  3. Gemini Flash Multimodal Audio (`gemini-flash-lite-latest` inline audio transcription)

Applies Stage-3 transcript cleaning (`clean_self_corrections_and_fillers`) and
Stage-3B ML #2 Phonetic Entity Repair before returning `VoiceTranscribeResponse`.
"""

from __future__ import annotations

import base64
import logging
import os
import time
from typing import Any

import httpx

from app.contracts import VoiceTranscribeResponse
from app.voice_nlu_service import VoiceNLUService

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 8 * 1024 * 1024  # 8 MB hard limit (~60s voice note)
SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

LANG_TO_SARVAM_BCP47: dict[str, str] = {
    "hi": "hi-IN",
    "en": "en-IN",
    "mr": "mr-IN",
    "bn": "bn-IN",
    "gu": "gu-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "ta": "ta-IN",
    "te": "te-IN",
    "pa": "pa-IN",
}

MIME_TO_EXT: dict[str, str] = {
    "audio/webm": "webm",
    "audio/webm;codecs=opus": "webm",
    "audio/ogg": "ogg",
    "audio/ogg;codecs=opus": "ogg",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/flac": "flac",
}


def _ext_from_mime(mime_type: str) -> str:
    clean = mime_type.split(";")[0].strip().lower()
    return MIME_TO_EXT.get(mime_type.lower().strip(), MIME_TO_EXT.get(clean, "webm"))


def _clean_mime(mime_type: str) -> str:
    clean = mime_type.split(";")[0].strip().lower()
    return clean if clean.startswith("audio/") else "audio/webm"


async def _call_sarvam_stt(
    audio_bytes: bytes,
    mime_type: str,
    language: str,
    prompt: str,
) -> dict[str, Any]:
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY not configured")

    ext = _ext_from_mime(mime_type)
    clean_mime = _clean_mime(mime_type)
    bcp47 = LANG_TO_SARVAM_BCP47.get(language, "unknown")

    data: dict[str, str] = {
        "model": "saaras:v3",
        "mode": "transcribe",
    }
    if bcp47:
        data["language_code"] = bcp47
    if prompt:
        data["prompt"] = prompt[:450]

    async with httpx.AsyncClient(timeout=18.0) as client:
        resp = await client.post(
            SARVAM_STT_URL,
            headers={"api-subscription-key": api_key},
            files={"file": (f"voice.{ext}", audio_bytes, clean_mime)},
            data=data,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Sarvam STT HTTP {resp.status_code}: {resp.text[:220]}")
        payload = resp.json()
        text = str(payload.get("transcript", "") or "").strip()
        if not text:
            raise RuntimeError("Sarvam STT returned empty transcript")
        return {
            "text": text,
            "language": str(payload.get("language_code") or language),
            "confidence": 0.94,
        }


async def _call_groq_whisper(
    audio_bytes: bytes,
    mime_type: str,
    language: str,
    prompt: str,
) -> dict[str, Any]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not configured")

    ext = _ext_from_mime(mime_type)
    clean_mime = _clean_mime(mime_type)

    # Whisper prefers omitted language or ISO-639-1; keep omitted when Hinglish so code-switching stays accurate
    data: dict[str, str] = {
        "model": "whisper-large-v3-turbo",
        "prompt": prompt[:700],
        "response_format": "verbose_json",
        "temperature": "0.0",
    }
    if language == "en":
        data["language"] = "en"

    async with httpx.AsyncClient(timeout=18.0) as client:
        resp = await client.post(
            GROQ_STT_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (f"voice.{ext}", audio_bytes, clean_mime)},
            data=data,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Groq Whisper HTTP {resp.status_code}: {resp.text[:220]}")
        payload = resp.json()
        text = str(payload.get("text", "") or "").strip()
        if not text:
            raise RuntimeError("Groq Whisper returned empty transcript")
        return {
            "text": text,
            "language": str(payload.get("language") or language),
            "confidence": 0.91,
        }


async def _call_gemini_audio(
    audio_bytes: bytes,
    mime_type: str,
    language: str,
    prompt: str,
) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")

    clean_mime = _clean_mime(mime_type)
    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    instruction = (
        f"Transcribe this Indian farmer's voice query VERBATIM (language hint: {language}). "
        f"Preserve agricultural measurements, numbers, crop names, and Hindi/Hinglish/English words accurately. "
        f"Context glossary: {prompt[:400]}. Return ONLY the transcript text."
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": instruction},
                    {"inline_data": {"mime_type": clean_mime, "data": b64_audio}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 256},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=body)
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini audio HTTP {resp.status_code}: {resp.text[:220]}")
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise RuntimeError("Gemini audio returned empty transcript")
        return {"text": text, "language": language, "confidence": 0.87}


async def transcribe_audio_cascade(
    audio_bytes: bytes,
    mime_type: str = "audio/webm",
    language: str = "hi",
    nlu: VoiceNLUService | None = None,
) -> VoiceTranscribeResponse:
    """
    Transcribe uploaded farmer voice note through Sarvam -> Groq Whisper -> Gemini Flash cascade,
    then run Stage-3 Wispr cleanup and Stage-3B phonetic glossary repair.
    """
    if not audio_bytes or len(audio_bytes) < 4:
        raise ValueError("Uploaded audio clip is empty or too short.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise ValueError("Audio clip exceeds 8 MB limit (max ~60 seconds).")

    t0 = time.perf_counter()
    nlu_svc = nlu or VoiceNLUService()
    prompt = nlu_svc.whisper_prompt

    provider_chain = [
        ("sarvam-saaras-v3", _call_sarvam_stt),
        ("groq-whisper-large-v3-turbo", _call_groq_whisper),
        ("gemini-flash-audio", _call_gemini_audio),
    ]

    errors: list[str] = []
    chosen_provider = ""
    asr_result: dict[str, Any] | None = None

    for provider_name, fn in provider_chain:
        try:
            asr_result = await fn(audio_bytes, mime_type, language, prompt)
            chosen_provider = provider_name
            break
        except Exception as exc:
            msg = f"{provider_name}: {str(exc)[:140]}"
            logger.warning("ASR cascade step skipped (%s)", msg)
            errors.append(msg)

    if asr_result is None:
        raise RuntimeError("All server ASR providers failed: " + " | ".join(errors))

    analyzed = nlu_svc.analyze(asr_result["text"])
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return VoiceTranscribeResponse(
        raw_transcript=analyzed["raw_transcript"],
        cleaned_transcript=analyzed["cleaned_transcript"],
        detected_language=str(asr_result.get("language") or language),
        provider=chosen_provider,
        confidence=float(asr_result.get("confidence") or 0.9),
        repairs=analyzed["repairs"],
        latency_ms=elapsed_ms,
    )


def configured_asr_providers() -> list[str]:
    """Return list of ASR providers whose API keys exist in runtime environment."""
    out = []
    if os.getenv("SARVAM_API_KEY", "").strip():
        out.append("sarvam-saaras")
    if os.getenv("GROQ_API_KEY", "").strip():
        out.append("groq-whisper-large-v3-turbo")
    if os.getenv("GEMINI_API_KEY", "").strip():
        out.append("gemini-flash-audio")
    out.append("browser-webspeech-fallback")
    return out
