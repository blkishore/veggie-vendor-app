"""Groq Whisper speech-to-text transcription helper (handles Tamil, Hindi, English & Tanglish)."""
from __future__ import annotations

import os
import httpx

GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

_MARKET_PROMPT = (
    "Local produce market order or catalog update in English, Tamil, Hindi, Tanglish, or Hinglish: "
    "thakkali, vengayam, urulaikizhangu, kothamalli, kathirikkai, vendakkai, kovakkai, "
    "murungaikkai, keerai, vazhaipoo, tamatar, pyaz, aloo, bhindi, dhania, kg, grams, bunch, rupees."
)


def is_groq_whisper_enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "voice.webm",
    content_type: str = "audio/webm",
    lang: str | None = None,
) -> dict:
    """Send recorded audio bytes to Groq Whisper and return {'text', 'provider', 'model'}."""
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    model = os.environ.get("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo").strip() or "whisper-large-v3-turbo"
    form_data = {
        "model": model,
        "prompt": _MARKET_PROMPT,
        "response_format": "json",
    }
    # For Tamil/Hindi UI, only pass language hint for pure ta/hi if explicitly requested;
    # leaving language unset lets Whisper handle Tanglish/Hinglish code-switching accurately.
    if lang in {"en", "ta", "hi"} and os.environ.get("GROQ_STRICT_LANG") == "true":
        form_data["language"] = lang

    resp = httpx.post(
        GROQ_TRANSCRIBE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        data=form_data,
        files={"file": (filename or "voice.webm", audio_bytes, content_type or "audio/webm")},
        timeout=30.0,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Groq Whisper HTTP {resp.status_code}: {resp.text[:300]}")
    payload = resp.json()
    return {
        "text": (payload.get("text") or "").strip(),
        "provider": "groq_whisper",
        "model": model,
    }
