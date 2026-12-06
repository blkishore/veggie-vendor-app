"""Authentication rate limiting, lockout protection, password policy, and magic-byte validators."""
from __future__ import annotations

from collections import defaultdict, deque
import threading
import time

MIN_PASSWORD_LENGTH = 8
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 300


def validate_password_strength(password: str) -> str | None:
    """Validate unified minimum password strength; returns an error message or None."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None


def get_client_ip(req) -> str:
    """Extract the originating client IP address from X-Forwarded-For or remote_addr."""
    forwarded = (req.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return forwarded or (req.remote_addr or "unknown")


class _AuthRateLimiter:
    """Thread-safe in-memory sliding window rate limiter and failed-login lockout tracker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._failed_logins: dict[tuple[str, str], tuple[int, float]] = {}

    def reset(self) -> None:
        """Clear all rate limit windows and lockouts (primarily for tests)."""
        with self._lock:
            self._buckets.clear()
            self._failed_logins.clear()

    def check_rate_limit(
        self, bucket: str, key: str, *, limit: int, window_seconds: int
    ) -> tuple[bool, int]:
        """Record a hit in `bucket` for `key`; return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        full_key = (bucket, key)
        with self._lock:
            dq = self._buckets[full_key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0

    def is_login_locked(self, ip: str, phone: str) -> tuple[bool, int]:
        """Return (locked, retry_after_seconds) if (ip, phone) exceeded failed login threshold."""
        now = time.monotonic()
        full_key = (ip or "unknown", (phone or "").strip())
        with self._lock:
            entry = self._failed_logins.get(full_key)
            if not entry:
                return False, 0
            count, locked_until = entry
            if locked_until > now:
                return True, max(1, int(locked_until - now) + 1)
            if count >= LOGIN_MAX_FAILURES and locked_until <= now:
                # Lockout elapsed; reset counter cleanly
                self._failed_logins.pop(full_key, None)
            return False, 0

    def record_login_failure(self, ip: str, phone: str) -> tuple[bool, int]:
        """Increment failure count for (ip, phone) and engage temporary lockout if threshold hit."""
        now = time.monotonic()
        full_key = (ip or "unknown", (phone or "").strip())
        with self._lock:
            count, locked_until = self._failed_logins.get(full_key, (0, 0.0))
            if locked_until > now:
                return True, max(1, int(locked_until - now) + 1)
            count += 1
            if count >= LOGIN_MAX_FAILURES:
                new_until = now + LOGIN_LOCKOUT_SECONDS
                self._failed_logins[full_key] = (count, new_until)
                return True, LOGIN_LOCKOUT_SECONDS
            self._failed_logins[full_key] = (count, 0.0)
            return False, 0

    def clear_login_failures(self, ip: str, phone: str) -> None:
        """Reset failure tracking after a successful login."""
        full_key = (ip or "unknown", (phone or "").strip())
        with self._lock:
            self._failed_logins.pop(full_key, None)


_limiter = _AuthRateLimiter()

check_rate_limit = _limiter.check_rate_limit
is_login_locked = _limiter.is_login_locked
record_login_failure = _limiter.record_login_failure
clear_login_failures = _limiter.clear_login_failures
reset_auth_rate_limits = _limiter.reset


def detect_image_magic_mime(data: bytes, *, allow_extra_formats: bool = False) -> str | None:
    """Inspect magic bytes to detect safe image MIME types; return None if unrecognized."""
    if not data or len(data) < 4:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if allow_extra_formats:
        if data.startswith(b"BM"):
            return "image/bmp"
        if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in {
            b"heic",
            b"heix",
            b"mif1",
            b"msf1",
            b"avif",
        }:
            return "image/heic"
    return None


def detect_audio_magic_mime(data: bytes) -> str | None:
    """Inspect magic bytes to detect supported recorded voice audio formats."""
    if not data or len(data) < 4:
        return None
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"ID3") or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    return None
