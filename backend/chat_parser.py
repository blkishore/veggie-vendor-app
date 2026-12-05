"""Conversational NLP & Gemini Intent Mode parser for vendor and customer chats."""
from __future__ import annotations

import json
import re
from typing import Any

from llm_provider import generate_text, get_active_provider
from product_matcher import ProductMatcher
from product_translator import get_lexicon_entries, resolve_produce_name

_UNIT_ALIASES = {
    "kg": "kg",
    "kgs": "kg",
    "kilo": "kg",
    "kilos": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "கிலோ": "kg",
    "किलो": "kg",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "கிராம்": "g",
    "ग्राम": "g",
    "bunch": "bunch",
    "bunches": "bunch",
    "kattu": "bunch",
    "கட்டு": "bunch",
    "गड्डी": "bunch",
    "piece": "piece",
    "pieces": "piece",
    "pc": "piece",
    "pcs": "piece",
    "nos": "piece",
    "unit": "piece",
    "units": "piece",
    "count": "piece",
    "பீஸ்": "piece",
    "पीस": "piece",
    "dozen": "dozen",
    "dozens": "dozen",
    "டஜன்": "dozen",
    "दर्जन": "dozen",
    "liter": "liter",
    "litre": "liter",
    "liters": "liter",
    "litres": "liter",
    "l": "liter",
    "pack": "pack",
    "packs": "pack",
    "pkt": "pack",
    "tray": "pack",
    "trays": "pack",
}

_PRICE_PATTERNS = [
    re.compile(r"(?:₹|rs\.?|rupees?|inr|ரூபாய்|ரூ|रुपये|रुपए)\s*(\d+(?:\.\d+)?)", re.IGNORECASE),
    re.compile(r"(\d+(?:\.\d+)?)\s*(?:₹|rs\.?|rupees?|inr|ரூபாய்|ரூ|रुपये|रुपए)(?:\s*/\s*\w+)?", re.IGNORECASE),
    re.compile(r"@\s*(\d+(?:\.\d+)?)", re.IGNORECASE),
]

_UNIT_RATE_SUFFIX_RE = re.compile(
    r"(?:/|\bper\s+)\s*(kilograms?|kilogram|kgs?|kilos?|gms?|grams?|gm|dozens?|dozen|bunches?|bunch|kattu|pieces?|pcs?|pc|nos|units?|unit|count|liters?|litres?|packs?|pkt|trays?|tray|kg|g|l)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

_QTY_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(kilograms?|kilogram|kgs?|kilos?|gms?|grams?|gm|g|dozens?|dozen|bunches?|bunch|kattu|pieces?|pcs?|pc|nos|units?|unit|count|liters?|litres?|l|packs?|pkt|trays?|tray|கிலோ|கிராம்|கட்டு|டஜன்|பீஸ்|किलो|ग्राम|गड्डी|दर्जन|पीस)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

_TOMORROW_RE = re.compile(
    r"\b(?:tomorrow|tmrw|nalakku|naalaikku|naalai|kal)\b|நாளை|कल",
    re.IGNORECASE | re.UNICODE,
)

_NOISE_WORDS = re.compile(
    r"\b(add|put|list|sell|selling|price|rate|stock|available|please|pls|plz|want|need|give|send|order|venum|vendum|kodu|chahiye|lena|hai|and|for|at|per|of|each|today|tomorrow|tmrw|nalakku|naalaikku|kal)\b",
    re.IGNORECASE,
)

_VENDOR_INTENT_CUES = re.compile(
    r"\b(pause|stop|hide|out of stock|unavailable|resume|enable|change|update|make|set|price to|remove)\b",
    re.IGNORECASE,
)

_CUSTOMER_INTENT_CUES = re.compile(
    r"\b(remove|delete|drop|without|no|change|make|instead|replace|cancel|last order|reduce|only)\b",
    re.IGNORECASE,
)


def _split_clauses(text: str) -> list[str]:
    normalized = (text or "").replace("\n", ",")
    normalized = re.sub(r"\s+(?:and|&|மற்றும்|और)\s+", ",", normalized, flags=re.IGNORECASE)
    return [c.strip() for c in normalized.split(",") if c.strip()]


def _find_existing_product(resolved_name: str, raw_name: str, existing_products: list[dict]) -> dict | None:
    r_lower = (resolved_name or "").strip().lower()
    raw_lower = (raw_name or "").strip().lower()
    for p in existing_products:
        p_name = (p.get("name") or "").strip().lower()
        if p_name and (p_name == r_lower or p_name == raw_lower):
            return p
        spellings = {s.strip().lower() for s in (p.get("common_spellings") or "").split(",") if s.strip()}
        if raw_lower in spellings or r_lower in spellings:
            return p
    return None


def _build_vendor_item(
    *,
    clause: str,
    raw_name: str,
    existing_products: list[dict],
    action: str = "upsert",
    price: float | None = None,
    stock: float | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    resolved = resolve_produce_name(raw_name, unit=unit)
    existing = _find_existing_product(resolved["name"], raw_name, existing_products)
    return {
        "input_text": clause,
        "action": action if action in {"upsert", "pause", "resume"} else "upsert",
        "raw_name": raw_name,
        "product_id": existing["id"] if existing else None,
        "name": existing["name"] if existing else resolved["name"],
        "name_ta": (existing.get("name_ta") if existing else None) or resolved["name_ta"],
        "name_hi": (existing.get("name_hi") if existing else None) or resolved["name_hi"],
        "common_spellings": (existing.get("common_spellings") if existing else None) or resolved["common_spellings"],
        "unit": unit or (existing.get("unit") if existing else None) or resolved["unit"],
        "category": (existing.get("category") if existing else None) or resolved.get("category", "vegetable"),
        "price": price,
        "stock": stock,
        "is_new_product": existing is None,
    }


def _parse_vendor_clause(clause: str, existing_products: list[dict]) -> dict | None:
    working = clause
    low = working.lower()
    action = "upsert"
    if any(w in low for w in ("pause", "out of stock", "unavailable", "stop selling", "hide")):
        action = "pause"
    elif any(w in low for w in ("resume", "re-enable", "enable")):
        action = "resume"

    # Extract quantity+unit first so "40 rs 20kg" never mistakes "rs 20" as price.
    stock: float | None = None
    unit: str | None = None
    qm = _QTY_UNIT_RE.search(working)
    if qm:
        qty_val = float(qm.group(1))
        raw_unit = qm.group(2).lower()
        norm_unit = _UNIT_ALIASES.get(raw_unit, raw_unit)
        if norm_unit == "g":
            stock = round(qty_val / 1000.0, 3)
            unit = "kg"
        elif norm_unit == "dozen":
            stock = round(qty_val * 12, 2)
            unit = "piece"
        else:
            stock = qty_val
            unit = norm_unit
        working = working[:qm.start()] + " " + working[qm.end():]

    price: float | None = None
    for pat in _PRICE_PATTERNS:
        m = pat.search(working)
        if m:
            price = float(m.group(1))
            working = working[:m.start()] + " " + working[m.end():]
            break

    if price is None and action == "upsert":
        num_m = re.search(r"\b(\d+(?:\.\d+)?)\b", working)
        if num_m:
            price = float(num_m.group(1))
            working = working[:num_m.start()] + " " + working[num_m.end():]

    rate_m = _UNIT_RATE_SUFFIX_RE.search(working)
    if rate_m:
        if not unit:
            raw_rate_unit = rate_m.group(1).lower()
            mapped_unit = _UNIT_ALIASES.get(raw_rate_unit, raw_rate_unit)
            unit = "kg" if mapped_unit == "g" else ("piece" if mapped_unit == "dozen" else mapped_unit)
        working = _UNIT_RATE_SUFFIX_RE.sub(" ", working)

    name_clean = _NOISE_WORDS.sub(" ", working)
    name_clean = _VENDOR_INTENT_CUES.sub(" ", name_clean)
    name_clean = re.sub(r"[/\-:;₹]+", " ", name_clean)
    name_clean = re.sub(r"\s+", " ", name_clean).strip()
    if not name_clean:
        return None

    return _build_vendor_item(
        clause=clause,
        raw_name=name_clean,
        existing_products=existing_products,
        action=action,
        price=price,
        stock=stock,
        unit=unit,
    )


def _gemini_vendor_intent(
    message: str,
    existing_products: list[dict],
    vendor_catalog: list[dict] | None = None,
) -> tuple[list[dict], str | None]:
    catalog_summary = ", ".join(
        f"{c.get('product_name')} (₹{c.get('price')}/{c.get('unit')}, {'available' if c.get('available') else 'paused'})"
        for c in (vendor_catalog or [])[:20]
    ) or "empty"
    system = (
        "You are an AI assistant for a vegetable/fruit vendor managing their store catalog. "
        "Understand English, Tamil, Hindi, Tanglish (e.g. thakkali=Tomato, vendakkai=Ladies Finger, kovakkai=Ivy Gourd), and Hinglish. "
        f"Current vendor catalog: {catalog_summary}. "
        "Extract the vendor's intent as strict JSON: "
        '{"reply": "short confirmation", "items": [{"action": "upsert|pause|resume", "name": "English produce name", "price": number_or_null, "stock": number_or_null, "unit": "kg|bunch|piece|liter|pack"}]}. '
        "Return ONLY raw JSON."
    )
    resp = generate_text(system, message, max_tokens=320, temperature=0.0)
    raw = (resp.get("text") or "").strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return [], None
    parsed = json.loads(m.group(0))
    items_out = []
    for row in parsed.get("items") or []:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        items_out.append(
            _build_vendor_item(
                clause=message,
                raw_name=str(row["name"]),
                existing_products=existing_products,
                action=str(row.get("action") or "upsert").lower(),
                price=float(row["price"]) if row.get("price") is not None else None,
                stock=float(row["stock"]) if row.get("stock") is not None else None,
                unit=str(row.get("unit")).lower() if row.get("unit") else None,
            )
        )
    reply = str(parsed.get("reply") or "").strip() or None
    return items_out, reply


def parse_vendor_catalog_message(
    message: str,
    existing_products: list[dict],
    vendor_catalog: list[dict] | None = None,
) -> tuple[list[dict], str | None, str]:
    """Parse vendor chat/voice into structured actions; returns (items, ai_reply, engine)."""
    text = (message or "").strip()
    if not text:
        return [], None, "deterministic"

    use_gemini_first = (
        get_active_provider() != "deterministic"
        and (bool(_VENDOR_INTENT_CUES.search(text)) or len(text.split()) >= 9)
    )
    if use_gemini_first:
        try:
            g_items, g_reply = _gemini_vendor_intent(text, existing_products, vendor_catalog)
            if g_items:
                return g_items, g_reply, "gemini_intent"
        except Exception:
            pass

    clauses = _split_clauses(text)
    parsed = []
    for clause in clauses:
        item = _parse_vendor_clause(clause, existing_products)
        if item:
            parsed.append(item)

    if parsed:
        return parsed, None, "deterministic"

    if get_active_provider() != "deterministic":
        try:
            g_items, g_reply = _gemini_vendor_intent(text, existing_products, vendor_catalog)
            if g_items:
                return g_items, g_reply, "gemini_intent"
        except Exception:
            pass

    return [], None, "deterministic"


def _extract_customer_qty(clause: str) -> float:
    low = clause.lower()
    if any(w in low for w in ("arai", "half", "aadha", "adha", "அரை", "आधा")):
        return 0.5
    if any(w in low for w in ("kaal", "quarter", "paav", "கால்")):
        return 0.25
    qm = _QTY_UNIT_RE.search(clause)
    if qm:
        val = float(qm.group(1))
        u = _UNIT_ALIASES.get(qm.group(2).lower(), qm.group(2).lower())
        if u == "g":
            return round(max(val / 1000.0, 0.1), 2)
        if u == "dozen":
            return round(val * 12, 2)
        return val
    num = re.search(r"(\d+(?:\.\d+)?)", clause)
    if num:
        val = float(num.group(1))
        if val > 0:
            return val
    return 1.0


def _match_customer_item(
    matcher: ProductMatcher,
    catalog_by_pid: dict[int, dict],
    clause: str,
    raw_name: str,
    qty: float,
    action: str = "add",
) -> dict[str, Any] | None:
    best = matcher.match(raw_name or clause, top_k=1)
    if not best or best[0]["confidence"] < 0.40:
        return None
    prod = best[0]["product"]
    pid = prod.get("id")
    vc = catalog_by_pid.get(int(pid)) if pid is not None else None
    in_stock = bool(vc and vc.get("available"))
    max_stock = vc.get("stock") if vc else None
    if action in {"add", "set"} and in_stock and max_stock is not None and max_stock > 0:
        qty = min(qty, float(max_stock))
    return {
        "input_text": clause,
        "action": action,
        "product_id": pid,
        "product_name": prod.get("name"),
        "product_name_ta": prod.get("name_ta"),
        "product_name_hi": prod.get("name_hi"),
        "unit": (vc.get("unit") if vc else None) or prod.get("unit") or "kg",
        "quantity": 0.0 if action == "remove" else qty,
        "confidence": best[0]["confidence"],
        "available_now": in_stock,
        "price": float(vc["price"]) if vc and vc.get("price") is not None else None,
        "max_stock": max_stock,
        "image_url": vc.get("image_url") if vc else None,
    }


def _gemini_customer_intent(
    message: str,
    vendor_catalog: list[dict],
    matcher: ProductMatcher,
    catalog_by_pid: dict[int, dict],
) -> dict[str, Any] | None:
    catalog_summary = ", ".join(
        f"{c.get('product_name')} (₹{c.get('price')}/{c.get('unit')}, stock {c.get('stock')})"
        for c in vendor_catalog[:25] if c.get("available")
    ) or "empty"
    system = (
        "You are an AI shopping assistant for a local produce store. Understand English, Tamil, Hindi, Tanglish, and Hinglish. "
        f"Available vendor items: {catalog_summary}. "
        "Parse the customer's message into strict JSON: "
        '{"intent": "order|preorder|modify|cancel_last_order", "reply": "friendly short reply", '
        '"items": [{"action": "add|set|remove", "name": "English produce name", "quantity": 1.0, "unit": "kg"}]}. '
        "Use action='remove' if they say remove/no/drop an item, action='set' if they say 'make tomato 3kg' or 'change onion to 2kg', "
        "and intent='cancel_last_order' if they ask to cancel their recent/last order. Return ONLY raw JSON."
    )
    resp = generate_text(system, message, max_tokens=300, temperature=0.0)
    raw = (resp.get("text") or "").strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    parsed = json.loads(m.group(0))
    intent = str(parsed.get("intent") or "order").lower()
    if intent not in {"order", "preorder", "modify", "cancel_last_order"}:
        intent = "order"

    matched_items = []
    unmatched_items = []
    for row in parsed.get("items") or []:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        act = str(row.get("action") or "add").lower()
        if act not in {"add", "set", "remove"}:
            act = "add"
        qty = float(row["quantity"]) if row.get("quantity") is not None else 1.0
        item = _match_customer_item(matcher, catalog_by_pid, message, str(row["name"]), qty, action=act)
        if item:
            matched_items.append(item)
        else:
            unmatched_items.append({"input_text": str(row["name"]), "quantity": qty})

    return {
        "intent": intent,
        "reply": str(parsed.get("reply") or "").strip() or None,
        "matched_items": matched_items,
        "unmatched_items": unmatched_items,
        "engine": "gemini_intent",
    }


def parse_customer_order_message(
    message: str,
    vendor_catalog: list[dict],
    all_products: list[dict],
) -> dict[str, Any]:
    """Parse customer chat/voice text into vendor-available order/modify/preorder/cancel actions."""
    text = (message or "").strip()
    catalog_by_pid = {int(c["product_id"]): c for c in vendor_catalog}
    combined_products = list(all_products)
    existing_names = {(p.get("name") or "").lower() for p in combined_products}
    for lex in get_lexicon_entries():
        if lex["name"].lower() not in existing_names:
            combined_products.append({"id": None, **lex})
    matcher = ProductMatcher(combined_products)

    use_gemini = (
        get_active_provider() != "deterministic"
        and (bool(_CUSTOMER_INTENT_CUES.search(text)) or len(text.split()) >= 9)
    )
    if use_gemini:
        try:
            g_res = _gemini_customer_intent(text, vendor_catalog, matcher, catalog_by_pid)
            if g_res and (g_res["matched_items"] or g_res["intent"] == "cancel_last_order"):
                return g_res
        except Exception:
            pass

    intent = "preorder" if _TOMORROW_RE.search(text) else "order"
    if re.search(r"\bcancel\b.*\border\b", text, re.IGNORECASE):
        return {
            "intent": "cancel_last_order",
            "reply": None,
            "matched_items": [],
            "unmatched_items": [],
            "engine": "deterministic",
        }

    clauses = _split_clauses(text)
    matched_items: list[dict[str, Any]] = []
    unmatched_items: list[dict[str, Any]] = []

    for clause in clauses:
        low_c = clause.lower()
        action = "remove" if re.search(r"\b(remove|delete|drop|without|no)\b", low_c) else (
            "set" if re.search(r"\b(make|change|set|instead)\b", low_c) else "add"
        )
        qty = _extract_customer_qty(clause)
        cleaned = _QTY_UNIT_RE.sub(" ", clause)
        cleaned = _NOISE_WORDS.sub(" ", cleaned)
        cleaned = _CUSTOMER_INTENT_CUES.sub(" ", cleaned)
        cleaned = re.sub(r"\d+(?:\.\d+)?", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        item = _match_customer_item(matcher, catalog_by_pid, clause, cleaned or clause, qty, action=action)
        if item:
            matched_items.append(item)
        else:
            unmatched_items.append({"input_text": clause, "quantity": qty})

    if not matched_items and get_active_provider() != "deterministic":
        try:
            g_res = _gemini_customer_intent(text, vendor_catalog, matcher, catalog_by_pid)
            if g_res and g_res["matched_items"]:
                return g_res
        except Exception:
            pass

    if any(it["action"] in {"remove", "set"} for it in matched_items) and intent == "order":
        intent = "modify"

    return {
        "intent": intent,
        "reply": None,
        "matched_items": matched_items,
        "unmatched_items": unmatched_items,
        "engine": "deterministic",
    }
