"""Multi-channel notification, branded WhatsApp alerts, and live tracking URL dispatcher."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
from typing import Any
from urllib.parse import quote

import httpx

from fcm_push import is_fcm_configured, send_push_to_tokens
from models import DeviceToken, NotificationMessage, db

logger = logging.getLogger(__name__)


def _normalize_phone_e164(phone: str | None) -> str | None:
    """Normalize local 10-digit Indian numbers or international numbers to +E.164."""
    raw = re.sub(r"[^\d+]", "", (phone or "").strip())
    if not raw:
        return None
    if raw.startswith("+"):
        return raw if len(raw) >= 10 else None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) >= 11:
        return f"+{digits}"
    return None


def get_brand_name(vendor_name: str | None = None) -> str:
    app_brand = os.environ.get("WHATSAPP_BUSINESS_NAME", "Veggie Vendor").strip() or "Veggie Vendor"
    if vendor_name and vendor_name.strip():
        return f"{vendor_name.strip()} ({app_brand})"
    return app_brand


def build_public_url(path: str | None, host_url: str | None = None) -> str | None:
    if not path:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return path
    base = os.environ.get("PUBLIC_APP_URL", "").strip().rstrip("/")
    if not base and host_url:
        base = host_url.strip().rstrip("/")
    clean_path = path if path.startswith("/") else f"/{path}"
    return f"{base}{clean_path}" if base else clean_path


def build_whatsapp_share_url(phone: str | None, text: str) -> str:
    norm = _normalize_phone_e164(phone)
    digits = norm.lstrip("+") if norm else ""
    encoded = quote(text or "")
    return f"https://wa.me/{digits}?text={encoded}" if digits else f"https://wa.me/?text={encoded}"


def is_whatsapp_cloud_configured() -> bool:
    return bool(
        os.environ.get("WHATSAPP_TOKEN", "").strip()
        and os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    )


def get_whatsapp_activate_url(text: str | None = None) -> str | None:
    raw = os.environ.get("WHATSAPP_BUSINESS_NUMBER", "").strip()
    norm = _normalize_phone_e164(raw)
    digits = norm.lstrip("+") if norm else re.sub(r"\D", "", raw)
    if not digits or len(digits) < 8:
        return None
    prompt = text or "Hi! Activate my Veggie Vendor order & delivery updates."
    return f"https://wa.me/{digits}?text={quote(prompt)}"


def is_whatsapp_webhook_configured() -> bool:
    return bool(os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip())


def verify_whatsapp_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    app_secret = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
    if not app_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def parse_meta_signed_request(signed_request: str, app_secret: str) -> dict[str, Any] | None:
    """Decode and HMAC-SHA256 verify a Meta Platform `signed_request` payload."""
    if not signed_request or not app_secret or "." not in signed_request:
        return None
    try:
        encoded_sig, encoded_payload = signed_request.split(".", 1)
        sig = base64.urlsafe_b64decode(encoded_sig + "=" * (-len(encoded_sig) % 4))
        payload_bytes = base64.urlsafe_b64decode(encoded_payload + "=" * (-len(encoded_payload) % 4))
        expected_sig = hmac.new(
            app_secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        data = json.loads(payload_bytes.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def is_twilio_configured() -> bool:
    return bool(
        os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
        and os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        and os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    )


def get_messaging_channels_status() -> dict[str, Any]:
    return {
        "in_app": True,
        "fcm_push": is_fcm_configured(),
        "whatsapp_cloud": is_whatsapp_cloud_configured(),
        "whatsapp_webhook": is_whatsapp_webhook_configured(),
        "whatsapp_activate_url": get_whatsapp_activate_url(),
        "twilio_sms": is_twilio_configured(),
        "whatsapp_business_name": get_brand_name(),
    }


def format_branded_alert_text(
    *,
    brand_name: str,
    title: str,
    body: str,
    tracking_url: str | None = None,
) -> str:
    lines = [f"*{brand_name}*", title, body]
    if tracking_url:
        lines.append(f"Track live & delivery updates: {tracking_url}")
    return "\n".join(lines)[:1000]


def _send_whatsapp_cloud_message(
    phone_e164: str,
    *,
    brand_name: str,
    title: str,
    body: str,
    tracking_url: str | None = None,
) -> bool:
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    phone_number_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not token or not phone_number_id:
        return False

    url = f"https://graph.facebook.com/v21.0/{phone_number_id}/messages"
    template_name = os.environ.get("WHATSAPP_TEMPLATE_NAME", "").strip()
    default_lang = (
        "en_US"
        if template_name in {
            "jaspers_market_order_confirmation_v1",
            "jaspers_market_image_cta_v1",
            "jaspers_market_plain_text_v1",
            "hello_world",
        }
        else "en"
    )
    template_lang = os.environ.get("WHATSAPP_TEMPLATE_LANG", default_lang).strip() or default_lang
    to_digits = phone_e164.lstrip("+")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    if template_name:
        param_brand = re.sub(r"\s+", " ", f"{brand_name or 'Veggie Vendor'}").strip()[:100] or "Veggie Vendor"
        param_title = re.sub(r"\s+", " ", f"{title or ''}").strip()[:120] or "-"
        param_body = re.sub(r"\s+", " ", f"{body} {tracking_url or ''}").strip()[:500] or "-"
        raw_count = os.environ.get("WHATSAPP_TEMPLATE_PARAM_COUNT", "").strip()
        if raw_count.isdigit():
            param_count = int(raw_count)
        elif template_name == "jaspers_market_order_confirmation_v1":
            param_count = 3
        elif template_name in {"hello_world", "jaspers_market_plain_text_v1", "jaspers_market_image_cta_v1"}:
            param_count = 0
        else:
            param_count = 2

        template_obj: dict[str, Any] = {
            "name": template_name,
            "language": {"code": template_lang},
        }
        if param_count >= 3:
            template_obj["components"] = [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": param_brand},
                    {"type": "text", "text": param_title},
                    {"type": "text", "text": param_body},
                ],
            }]
        elif param_count == 2:
            template_obj["components"] = [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": re.sub(r"\s+", " ", f"{param_brand}: {param_title}").strip()[:120]},
                    {"type": "text", "text": param_body},
                ],
            }]
        elif param_count == 1:
            template_obj["components"] = [{
                "type": "body",
                "parameters": [{"type": "text", "text": param_body}],
            }]

        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to_digits,
            "type": "template",
            "template": template_obj,
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_digits,
            "type": "text",
            "text": {
                "preview_url": True,
                "body": format_branded_alert_text(
                    brand_name=brand_name,
                    title=title,
                    body=body,
                    tracking_url=tracking_url,
                ),
            },
        }

    res = httpx.post(url, headers=headers, json=payload, timeout=6.0)
    if not (200 <= res.status_code < 300):
        logger.warning("WhatsApp Cloud API send failed (%s) to %s: %s", res.status_code, to_digits, res.text[:300])
        return False
    return True


def send_whatsapp_text_reply(phone_digits: str, message_text: str) -> bool:
    """Send a free-form 24h customer-service reply over WhatsApp Cloud API."""
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    phone_number_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    clean_digits = re.sub(r"\D", "", phone_digits or "")
    if not token or not phone_number_id or not clean_digits:
        return False
    res = httpx.post(
        f"https://graph.facebook.com/v21.0/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "messaging_product": "whatsapp",
            "to": clean_digits,
            "type": "text",
            "text": {"preview_url": True, "body": message_text[:1000]},
        },
        timeout=6.0,
    )
    if not (200 <= res.status_code < 300):
        logger.warning("WhatsApp Cloud API reply failed (%s) to %s: %s", res.status_code, clean_digits, res.text[:300])
        return False
    return True


def _send_twilio_message(phone_e164: str, message_text: str) -> bool:
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    if not sid or not auth_token or not from_num:
        return False
    to_val = f"whatsapp:{phone_e164}" if from_num.startswith("whatsapp:") and not phone_e164.startswith("whatsapp:") else phone_e164
    res = httpx.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        auth=(sid, auth_token),
        data={"From": from_num, "To": to_val, "Body": message_text[:1000]},
        timeout=6.0,
    )
    return 200 <= res.status_code < 300


def dispatch_message(
    user_id: int | None,
    *,
    role: str,
    category: str,
    title: str,
    body: str,
    order_id: int | None = None,
    vendor_id: int | None = None,
    metadata: dict[str, Any] | None = None,
    phone: str | None = None,
    vendor_name: str | None = None,
    tracking_code: str | None = None,
    tracking_url: str | None = None,
    push_fn=None,
    push_enabled_fn=None,
) -> dict[str, Any] | None:
    """Persist an in-app NotificationMessage and fan out to FCM push and optional WhatsApp/SMS."""
    if not user_id:
        return None

    channels = ["in_app"]
    brand_name = get_brand_name(vendor_name)
    branded_text = format_branded_alert_text(
        brand_name=brand_name,
        title=title,
        body=body,
        tracking_url=tracking_url,
    )
    clean_meta = dict(metadata or {})
    if tracking_code:
        clean_meta["tracking_code"] = tracking_code
    if tracking_url:
        clean_meta["tracking_url"] = tracking_url
    clean_meta["brand_name"] = brand_name
    clean_meta["whatsapp_share_url"] = build_whatsapp_share_url(phone, branded_text)

    row = NotificationMessage(
        user_id=int(user_id),
        role=(role or "customer")[:20],
        category=(category or "general")[:40],
        title=(title or "Notification")[:160],
        body=str(body or ""),
        order_id=order_id,
        vendor_id=vendor_id,
        is_read=False,
        metadata_json=clean_meta or None,
    )
    db.session.add(row)
    db.session.commit()

    fcm_check = push_enabled_fn or is_fcm_configured
    fcm_send = push_fn or send_push_to_tokens
    try:
        if fcm_check():
            tokens = [
                r.token
                for r in DeviceToken.query.filter_by(user_id=int(user_id)).all()
                if r.token
            ]
            if tokens:
                push_data = {
                    "type": category,
                    **({"order_id": str(order_id)} if order_id is not None else {}),
                    **({"vendor_id": str(vendor_id)} if vendor_id is not None else {}),
                    **({"tracking_code": tracking_code} if tracking_code else {}),
                    **({"tracking_url": tracking_url} if tracking_url else {}),
                }
                res = fcm_send(tokens, f"{brand_name} · {title}", body, data=push_data)
                if res.get("sent", 0) > 0:
                    channels.append("fcm_push")
                stale = res.get("unregistered_tokens") or []
                if stale:
                    DeviceToken.query.filter(DeviceToken.token.in_(stale)).delete(synchronize_session=False)
                    db.session.commit()
    except Exception as exc:
        logger.warning("FCM fanout failed for user %s: %s", user_id, exc)

    norm_phone = _normalize_phone_e164(phone)
    if norm_phone:
        if is_whatsapp_cloud_configured():
            try:
                if _send_whatsapp_cloud_message(
                    norm_phone,
                    brand_name=brand_name,
                    title=title,
                    body=body,
                    tracking_url=tracking_url,
                ):
                    channels.append("whatsapp_cloud")
            except Exception as exc:
                logger.debug("WhatsApp Cloud send skipped: %s", exc)
        if is_twilio_configured():
            try:
                if _send_twilio_message(norm_phone, branded_text):
                    channels.append("twilio_sms")
            except Exception as exc:
                logger.debug("Twilio send skipped: %s", exc)

    return {"notification": row.to_dict(), "channels": channels}


def format_order_items_summary(order_items: list) -> str:
    parts = []
    for it in order_items:
        name = getattr(getattr(it, "product", None), "name", None) or (
            it.get("product_name") if isinstance(it, dict) else None
        ) or f"Item #{getattr(it, 'product_id', None) or (it.get('product_id') if isinstance(it, dict) else '')}"
        qty = getattr(it, "quantity", None) if not isinstance(it, dict) else it.get("quantity")
        unit = getattr(getattr(it, "product", None), "unit", None) or (
            it.get("unit") if isinstance(it, dict) else ""
        ) or ""
        parts.append(f"{name} {qty}{unit}".strip())
    return ", ".join(parts)
