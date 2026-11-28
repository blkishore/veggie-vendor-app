"""Gemini Vision scanner for produce photos, stall rate boards, and mandi purchase bills."""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.request
from typing import Any

from chat_parser import _build_vendor_item


def is_vision_enabled() -> bool:
    """Return True when GEMINI_API_KEY is set and deterministic test override is not active."""
    if os.environ.get("LLM_PROVIDER", "").strip().lower() == "deterministic":
        return False
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _call_gemini_vision(image_bytes: bytes, mime_type: str, mode: str) -> tuple[dict[str, Any], str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("vision_unavailable")
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    mode_hint = {
        "bill": "This image is likely a wholesale mandi bill/receipt (handwritten or printed, in English, Tamil, Hindi, or Tanglish).",
        "catalog": "This image is likely fresh vegetables/fruits or a shop price/rate board.",
    }.get(mode, "Auto-detect whether this image is a vegetable/fruit photo, a shop rate board, or a wholesale mandi bill.")

    system_prompt = (
        "You are an Indian local vegetable vendor assistant analyzing a photo.\n"
        f"{mode_hint}\n"
        "Identify all produce items visible (vegetables, fruits, greens, flowers, groceries).\n"
        "Convert Tamil/Hindi/Tanglish names (e.g. thakkali, தக்காளி, टमाटर -> Tomato) to clear common English names, "
        "and extract quantities, wholesale unit cost (INR per unit), and retail selling price (INR per unit).\n"
        "If only a line total and quantity are written on a bill, compute unit_cost = line_total / quantity.\n"
        "Reply ONLY with valid JSON matching:\n"
        '{"detected_type":"produce_photo"|"mandi_bill"|"rate_board","summary":"short summary","items":[{"name":"Tomato","unit":"kg","quantity":10,"unit_cost":28,"selling_price":40,"confidence":0.92}]}'
    )

    body = json.dumps({
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "inline_data": {
                            "mime_type": mime_type or "image/jpeg",
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        }
                    },
                    {"text": "Extract the produce items, units, quantities, costs, and prices as JSON."},
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 900,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    candidates = payload.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    text = "".join(p.get("text", "") for p in parts).strip()
    parsed = _extract_json_object(text)
    if not parsed:
        raise ValueError("Could not extract structured produce items from image")
    return parsed, model


def scan_produce_or_bill_image(
    image_bytes: bytes,
    *,
    mime_type: str = "image/jpeg",
    mode: str = "auto",
    existing_products: list[dict] | None = None,
    vendor_catalog: list[dict] | None = None,
) -> dict[str, Any]:
    """Scan a vegetable photo or mandi bill and resolve items against the produce lexicon."""
    if not image_bytes:
        raise ValueError("Image data is required")
    if not is_vision_enabled():
        raise RuntimeError("vision_unavailable")

    raw_result, model = _call_gemini_vision(image_bytes, mime_type, mode)
    existing_products = existing_products or []
    catalog_by_pid = {
        int(row["product_id"]): row
        for row in (vendor_catalog or [])
        if row.get("product_id") is not None
    }

    normalized_items: list[dict[str, Any]] = []
    for raw_it in raw_result.get("items") or []:
        if not isinstance(raw_it, dict):
            continue
        raw_name = str(raw_it.get("name") or "").strip()
        if not raw_name:
            continue
        unit = str(raw_it.get("unit") or "").strip().lower() or None

        def _num(val: Any) -> float | None:
            if val is None or val == "":
                return None
            try:
                parsed = float(val)
                return round(parsed, 2) if parsed >= 0 else None
            except (TypeError, ValueError):
                return None

        qty = _num(raw_it.get("quantity") if raw_it.get("quantity") is not None else raw_it.get("stock"))
        unit_cost = _num(raw_it.get("unit_cost"))
        total_cost = _num(raw_it.get("total_cost") or raw_it.get("purchase_cost"))
        if unit_cost is None and total_cost is not None and qty and qty > 0:
            unit_cost = round(total_cost / qty, 2)
        selling_price = _num(raw_it.get("selling_price") if raw_it.get("selling_price") is not None else raw_it.get("price"))

        built = _build_vendor_item(
            clause=raw_name,
            raw_name=raw_name,
            existing_products=existing_products,
            action="upsert",
            price=selling_price,
            stock=qty,
            unit=unit,
        )
        cat_row = catalog_by_pid.get(int(built["product_id"])) if built.get("product_id") else None
        if built["price"] is None and cat_row and cat_row.get("price") is not None:
            built["price"] = float(cat_row["price"])
        if built["price"] is None and unit_cost is not None and unit_cost > 0:
            # Suggest ~25% retail margin when a wholesale bill only shows purchase rate
            built["price"] = round(unit_cost * 1.25, 2)

        built["quantity"] = qty if qty is not None else 1.0
        built["unit_cost"] = unit_cost if unit_cost is not None else 0.0
        built["confidence"] = round(min(max(float(raw_it.get("confidence") or 0.85), 0.0), 1.0), 2)
        if cat_row and cat_row.get("image_url"):
            built["existing_image_url"] = cat_row["image_url"]
        normalized_items.append(built)

    detected_type = str(raw_result.get("detected_type") or "produce_photo").strip()
    if detected_type not in {"produce_photo", "mandi_bill", "rate_board"}:
        detected_type = "produce_photo"

    return {
        "detected_type": detected_type,
        "summary": str(raw_result.get("summary") or f"Detected {len(normalized_items)} item(s).").strip(),
        "items": normalized_items,
        "provider": "gemini",
        "model": model,
    }
