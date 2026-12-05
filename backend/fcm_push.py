"""Firebase Cloud Messaging (FCM HTTP v1) push notification helper."""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx
import jwt

logger = logging.getLogger(__name__)

_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_token_cache: dict[str, Any] = {"access_token": None, "expires_at": 0.0, "client_email": None}


def _normalize_service_account(parsed: Any) -> dict[str, Any] | None:
    if not isinstance(parsed, dict):
        return None
    pk = parsed.get("private_key")
    if not isinstance(pk, str) or not pk.strip():
        return None
    if "\\n" in pk and "\n" not in pk:
        parsed = {**parsed, "private_key": pk.replace("\\n", "\n")}
    return parsed


def _load_service_account() -> dict[str, Any] | None:
    """Load Firebase service account credentials from env JSON or file path."""
    raw = (
        os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON")
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        or ""
    ).strip()
    if not raw:
        return None
    if raw.startswith("{"):
        try:
            return _normalize_service_account(json.loads(raw))
        except json.JSONDecodeError as exc:
            logger.warning("Invalid FIREBASE_SERVICE_ACCOUNT_JSON: %s", exc)
            return None
    if os.path.isfile(raw):
        try:
            with open(raw, "r", encoding="utf-8") as fh:
                return _normalize_service_account(json.load(fh))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed reading Firebase service account file: %s", exc)
            return None
    logger.warning("FIREBASE_SERVICE_ACCOUNT_JSON is neither valid JSON nor an existing file path.")
    return None


def is_fcm_configured() -> bool:
    """Return True when valid Firebase service account credentials are available."""
    sa = _load_service_account()
    return bool(sa and sa.get("project_id") and sa.get("client_email") and sa.get("private_key"))


def _get_fcm_access_token(sa: dict[str, Any]) -> str:
    now = time.time()
    if (
        _token_cache["access_token"]
        and _token_cache["client_email"] == sa.get("client_email")
        and now < float(_token_cache["expires_at"]) - 60
    ):
        return _token_cache["access_token"]

    assertion = jwt.encode(
        {
            "iss": sa["client_email"],
            "scope": _FCM_SCOPE,
            "aud": _OAUTH_TOKEN_URL,
            "iat": int(now),
            "exp": int(now) + 3600,
        },
        sa["private_key"],
        algorithm="RS256",
    )
    resp = httpx.post(
        _OAUTH_TOKEN_URL,
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
        timeout=8.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    access_token = payload["access_token"]
    expires_in = int(payload.get("expires_in", 3600))
    _token_cache["access_token"] = access_token
    _token_cache["expires_at"] = now + expires_in
    _token_cache["client_email"] = sa.get("client_email")
    return access_token


def send_push_to_tokens(
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send an FCM HTTP v1 notification to device tokens, returning delivery counts."""
    clean_tokens = [t.strip() for t in tokens if isinstance(t, str) and t.strip()]
    if not clean_tokens:
        return {"sent": 0, "failed": 0, "unregistered_tokens": [], "skipped": "no_tokens"}

    sa = _load_service_account()
    if not sa or not sa.get("project_id"):
        return {"sent": 0, "failed": 0, "unregistered_tokens": [], "skipped": "not_configured"}

    access_token = _get_fcm_access_token(sa)
    project_id = sa["project_id"]
    endpoint = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    str_data = {str(k): str(v) for k, v in (data or {}).items() if v is not None}

    sent = 0
    failed = 0
    unregistered: list[str] = []
    for token in clean_tokens:
        message_payload = {
            "message": {
                "token": token,
                "notification": {"title": title, "body": body},
                "data": str_data,
                "android": {
                    "priority": "high",
                    "notification": {
                        "channel_id": "veggie_alerts",
                        "sound": "default",
                    },
                },
            }
        }
        try:
            res = httpx.post(endpoint, headers=headers, json=message_payload, timeout=6.0)
            if 200 <= res.status_code < 300:
                sent += 1
            else:
                failed += 1
                logger.warning("FCM send failed (%s): %s", res.status_code, res.text[:240])
                if res.status_code == 404 or "UNREGISTERED" in res.text:
                    unregistered.append(token)
        except Exception as exc:
            failed += 1
            logger.warning("FCM send exception: %s", exc)

    return {"sent": sent, "failed": failed, "unregistered_tokens": unregistered}
