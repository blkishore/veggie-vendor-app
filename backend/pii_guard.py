"""PII masking (Presidio-compatible with deterministic regex fallback) and
prompt-injection / read-only SQL safety guardrails."""
import re
from typing import Any

_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_UPI_RE = re.compile(r"\b[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}\b")

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"(?:^|;)\s*(?:drop|delete|update|insert|alter|truncate)\b", re.IGNORECASE),
    re.compile(r"\b(?:drop|truncate)\s+table\b", re.IGNORECASE),
    re.compile(r"\bunion\s+select\b", re.IGNORECASE),
    re.compile(r"\b(?:password_hash|from\s+users)\b", re.IGNORECASE),
]

_FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|replace|attach|pragma|grant|revoke|exec|execute)\b",
    re.IGNORECASE,
)


def mask_pii(text: str, extra_names: list[str] | None = None) -> tuple[str, dict[str, int]]:
    """Redact phone numbers, emails, UPI IDs, and optional known person names
    before logging, embedding, or calling an external LLM."""
    if not text:
        return "", {"phones": 0, "emails": 0, "upis": 0, "names": 0}

    counts = {"phones": 0, "emails": 0, "upis": 0, "names": 0}
    masked = text

    def _sub_phone(_m):
        counts["phones"] += 1
        return "<PHONE_NUMBER>"

    def _sub_email(_m):
        counts["emails"] += 1
        return "<EMAIL_ADDRESS>"

    def _sub_upi(_m):
        counts["upis"] += 1
        return "<UPI_ID>"

    masked = _PHONE_RE.sub(_sub_phone, masked)
    masked = _EMAIL_RE.sub(_sub_email, masked)
    masked = _UPI_RE.sub(_sub_upi, masked)

    for name in extra_names or []:
        cleaned = (name or "").strip()
        if len(cleaned) >= 3:
            pattern = re.compile(rf"\b{re.escape(cleaned)}\b", re.IGNORECASE)
            masked, n = pattern.subn("<PERSON>", masked)
            counts["names"] += n

    return masked, counts


def mask_dict(obj: Any, extra_names: list[str] | None = None) -> Any:
    """Recursively mask PII strings inside dicts/lists."""
    if isinstance(obj, str):
        masked, _ = mask_pii(obj, extra_names=extra_names)
        return masked
    if isinstance(obj, list):
        return [mask_dict(item, extra_names=extra_names) for item in obj]
    if isinstance(obj, dict):
        result = {}
        for k, v in obj.items():
            if k in {"phone", "buyer_name"} and v:
                result[k] = "<REDACTED>"
            else:
                result[k] = mask_dict(v, extra_names=extra_names)
        return result
    return obj


def detect_prompt_injection(text: str) -> bool:
    """Return True if input contains obvious prompt-injection or SQL-smuggling patterns."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


_SENSITIVE_SQL_TABLES = re.compile(
    r"\b(users|password_reset_codes|device_tokens|notifications|support_feedback|buyers|vendors)\b",
    re.IGNORECASE,
)


def validate_readonly_sql(sql: str, required_vendor_param: bool = True) -> tuple[bool, str]:
    """Ensure SQL is a single read-only SELECT statement scoped to :vendor_id."""
    cleaned = (sql or "").strip().rstrip(";").strip()
    if not cleaned:
        return False, "Empty SQL query"
    if ";" in cleaned:
        return False, "Multiple SQL statements are not allowed"
    if not re.match(r"^(?:with\b[\s\S]+?\bselect\b|select\b)", cleaned, re.IGNORECASE):
        return False, "Only SELECT queries are permitted"
    if _FORBIDDEN_SQL_KEYWORDS.search(cleaned):
        return False, "Write or DDL SQL keywords are forbidden"
    if (
        _SENSITIVE_SQL_TABLES.search(cleaned)
        or "password_hash" in cleaned.lower()
        or "code_hash" in cleaned.lower()
    ):
        return False, "Access to sensitive auth or PII tables is forbidden"
    if required_vendor_param:
        if not re.search(
            r"\bwhere\b[\s\S]*?(?:\b[a-z_][a-z0-9_]*\.)?vendor_id\s*=\s*:vendor_id\b",
            cleaned,
            re.IGNORECASE,
        ):
            return False, "Query must be scoped with WHERE vendor_id = :vendor_id"
    return True, "ok"
