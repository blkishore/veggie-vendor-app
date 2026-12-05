"""Automatic retail produce price lookup (live web snippet with offline India market baseline)."""
from __future__ import annotations

import html
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import quote_plus

import httpx

_CACHE_TTL_SECONDS = 21600.0  # 6 hours
_CACHE_LOCK = threading.Lock()
_PRICE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

# Curated Indian (Chennai retail reference) produce prices (INR per default unit) used when offline or unreachable.
BASELINE_RETAIL_PRICES: dict[str, tuple[float, str]] = {
    "tomato": (40.0, "kg"),
    "onion": (58.0, "kg"),
    "small onion": (85.0, "kg"),
    "potato": (36.0, "kg"),
    "brinjal": (42.0, "kg"),
    "carrot": (48.0, "kg"),
    "ladies finger": (38.0, "kg"),
    "cauliflower": (44.0, "piece"),
    "cabbage": (38.0, "kg"),
    "green chilli": (68.0, "kg"),
    "red chilli": (220.0, "kg"),
    "capsicum": (70.0, "kg"),
    "cucumber": (40.0, "kg"),
    "drumstick": (82.0, "kg"),
    "beans": (65.0, "kg"),
    "broad beans": (65.0, "kg"),
    "cluster beans": (60.0, "kg"),
    "green peas": (90.0, "kg"),
    "beetroot": (50.0, "kg"),
    "radish": (35.0, "kg"),
    "garlic": (185.0, "kg"),
    "ginger": (155.0, "kg"),
    "lemon": (5.0, "piece"),
    "raw banana": (12.0, "piece"),
    "banana flower": (25.0, "piece"),
    "banana stem": (20.0, "piece"),
    "bitter gourd": (50.0, "kg"),
    "bottle gourd": (35.0, "piece"),
    "ridge gourd": (55.0, "kg"),
    "snake gourd": (50.0, "kg"),
    "ivy gourd": (55.0, "kg"),
    "ash gourd": (35.0, "kg"),
    "pumpkin": (40.0, "kg"),
    "sweet potato": (50.0, "kg"),
    "elephant yam": (60.0, "kg"),
    "taro root": (60.0, "kg"),
    "coriander": (15.0, "bunch"),
    "curry leaves": (10.0, "bunch"),
    "mint": (15.0, "bunch"),
    "spinach": (20.0, "bunch"),
    "amaranth greens": (20.0, "bunch"),
    "fenugreek leaves": (20.0, "bunch"),
    "spring onion": (25.0, "bunch"),
    "corn": (25.0, "piece"),
    "sweet corn": (30.0, "piece"),
    "mushroom": (60.0, "pack"),
    "baby corn": (45.0, "pack"),
    "broccoli": (70.0, "piece"),
    "banana": (60.0, "bunch"),
    "coconut": (30.0, "piece"),
    "tender coconut": (45.0, "piece"),
    "mango": (120.0, "kg"),
    "apple": (175.0, "kg"),
    "orange": (72.0, "kg"),
    "sweet lime": (85.0, "kg"),
    "grapes": (135.0, "kg"),
    "papaya": (48.0, "kg"),
    "guava": (65.0, "kg"),
    "watermelon": (28.0, "kg"),
    "muskmelon": (45.0, "kg"),
    "pomegranate": (150.0, "kg"),
    "pineapple": (65.0, "piece"),
    "sapota": (70.0, "kg"),
    "custard apple": (100.0, "kg"),
    "jackfruit": (60.0, "kg"),
    "pear": (160.0, "kg"),
    "kiwi": (35.0, "piece"),
    "dragon fruit": (90.0, "piece"),
    "avocado": (110.0, "piece"),
    "palm fruit": (40.0, "piece"),
    "strawberry": (120.0, "pack"),
    "tamarind": (160.0, "kg"),
    "groundnut": (130.0, "kg"),
    "eggs": (7.0, "piece"),
    "egg": (7.0, "piece"),
    "milk": (54.0, "liter"),
    "bread": (45.0, "pack"),
    "paneer": (95.0, "pack"),
    "curd": (40.0, "pack"),
}

_CURRENCY_PRICE_RE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*(\d{1,4}(?:\.\d{1,2})?)",
    re.IGNORECASE,
)


def _baseline_price(name: str, unit: str | None) -> tuple[float, str]:
    low = (name or "").strip().lower()
    if low in BASELINE_RETAIL_PRICES:
        base_price, base_unit = BASELINE_RETAIL_PRICES[low]
        target_unit = (unit or base_unit or "kg").strip().lower()
        return base_price, target_unit
    for key, (val, base_unit) in BASELINE_RETAIL_PRICES.items():
        if key in low or low in key:
            target_unit = (unit or base_unit or "kg").strip().lower()
            return val, target_unit
    target_unit = (unit or "kg").strip().lower()
    fallback = 10.0 if target_unit == "piece" else (20.0 if target_unit == "bunch" else 40.0)
    return fallback, target_unit


def _extract_web_price(html_text: str, unit: str) -> float | None:
    cleaned = html.unescape(re.sub(r"<[^>]+>", " ", html_text or ""))
    candidates: list[float] = []
    min_bound = 2.0 if unit in {"piece", "bunch"} else 10.0
    max_bound = 400.0 if unit in {"piece", "bunch"} else 1200.0
    for match in _CURRENCY_PRICE_RE.finditer(cleaned):
        try:
            val = float(match.group(1))
        except ValueError:
            continue
        if min_bound <= val <= max_bound:
            candidates.append(val)
        if len(candidates) >= 8:
            break
    if not candidates:
        return None
    candidates.sort()
    mid = len(candidates) // 2
    return round(candidates[mid], 2)


def fetch_market_price(
    name: str,
    unit: str | None = None,
    *,
    allow_live_web: bool = True,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> dict[str, Any]:
    """Fetch suggested Indian retail INR price per unit (live web lookup + offline baseline fallback)."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("product name is required")

    baseline_val, resolved_unit = _baseline_price(clean_name, unit)
    cache_key = f"{clean_name.lower()}::{resolved_unit}"
    now = time.monotonic()

    with _CACHE_LOCK:
        cached = _PRICE_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
            return dict(cached[1])

    live_price: float | None = None
    if allow_live_web:
        query = quote_plus(f"{clean_name} retail price per {resolved_unit} today india rupees")
        url = f"https://html.duckduckgo.com/html/?q={query}"
        try:
            with client_factory(
                timeout=2.5,
                headers={"User-Agent": "Mozilla/5.0 (compatible; VeggieVendorPriceBot/1.0)"},
                follow_redirects=True,
            ) as client:
                resp = client.get(url)
                if resp.status_code == 200:
                    live_price = _extract_web_price(resp.text, resolved_unit)
        except Exception:
            live_price = None

    result = {
        "name": clean_name,
        "unit": resolved_unit,
        "price": live_price if live_price is not None else baseline_val,
        "currency": "INR",
        "source": "live_web" if live_price is not None else "market_baseline",
    }
    with _CACHE_LOCK:
        _PRICE_CACHE[cache_key] = (now, dict(result))
    return result
