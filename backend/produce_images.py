"""Automatic produce image resolver (AI + Wikipedia/Wikimedia Commons lookup + tailored SVG fallback)."""
from __future__ import annotations

from html import escape
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import quote_plus

import httpx

from llm_provider import generate_text, get_active_provider
from product_translator import resolve_produce_name

_CACHE_TTL_SECONDS = 86400.0  # 24 hours
_CACHE_LOCK = threading.Lock()
_IMAGE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

_WIKI_USER_AGENT = "VeggieVendorApp/1.1 (https://github.com/blkishore/veggie-vendor-app)"

# Curated canonical produce names -> accurate English Wikipedia article titles for real photo thumbnails
_WIKIPEDIA_TITLE_MAP: dict[str, str] = {
    "tomato": "Tomato",
    "onion": "Onion",
    "small onion": "Shallot",
    "potato": "Potato",
    "brinjal": "Eggplant",
    "carrot": "Carrot",
    "ladies finger": "Okra",
    "cauliflower": "Cauliflower",
    "cabbage": "Cabbage",
    "green chilli": "Chili_pepper",
    "red chilli": "Dry_chilli",
    "capsicum": "Bell_pepper",
    "cucumber": "Cucumber",
    "drumstick": "Moringa_oleifera",
    "beans": "Green_bean",
    "broad beans": "Lablab_purpureus",
    "cluster beans": "Guar",
    "long beans": "Asparagus_pea",
    "green peas": "Pea",
    "beetroot": "Beetroot",
    "radish": "Radish",
    "turnip": "Turnip",
    "chayote": "Chayote",
    "corn": "Maize",
    "sweet corn": "Sweet_corn",
    "baby corn": "Baby_corn",
    "mushroom": "Agaricus_bisporus",
    "broccoli": "Broccoli",
    "garlic": "Garlic",
    "ginger": "Ginger",
    "lemon": "Lemon",
    "raw banana": "Cooking_banana",
    "banana flower": "Banana",
    "banana stem": "Banana",
    "raw mango": "Mango",
    "raw papaya": "Papaya",
    "raw jackfruit": "Jackfruit",
    "turkey berry": "Solanum_torvum",
    "amla": "Phyllanthus_emblica",
    "bitter gourd": "Momordica_charantia",
    "bottle gourd": "Calabash",
    "ridge gourd": "Luffa",
    "snake gourd": "Trichosanthes_cucumerina",
    "ivy gourd": "Coccinia_grandis",
    "ash gourd": "Wax_gourd",
    "pumpkin": "Pumpkin",
    "pointed gourd": "Trichosanthes_dioica",
    "sweet potato": "Sweet_potato",
    "elephant yam": "Amorphophallus_paeoniifolius",
    "taro root": "Taro",
    "tapioca": "Cassava",
    "karunai kizhangu": "Amorphophallus_paeoniifolius",
    "koorkan": "Coleus_rotundifolius",
    "coriander": "Coriander",
    "curry leaves": "Curry_tree",
    "mint": "Mentha",
    "spinach": "Spinach",
    "amaranth greens": "Amaranth",
    "drumstick leaves": "Moringa_oleifera",
    "fenugreek leaves": "Fenugreek",
    "ponnanganni": "Alternanthera_sessilis",
    "manathakkali": "Solanum_nigrum",
    "agathi keerai": "Sesbania_grandiflora",
    "sorrel leaves": "Sorrel",
    "vallarai": "Centella_asiatica",
    "thoothuvalai": "Solanum_trilobatum",
    "spring onion": "Scallion",
    "dill leaves": "Dill",
    "lettuce": "Lettuce",
    "banana": "Banana",
    "coconut": "Coconut",
    "tender coconut": "Coconut_water",
    "mango": "Mango",
    "apple": "Apple",
    "orange": "Orange_(fruit)",
    "sweet lime": "Citrus_limetta",
    "grapes": "Grape",
    "papaya": "Papaya",
    "guava": "Guava",
    "watermelon": "Watermelon",
    "muskmelon": "Muskmelon",
    "pomegranate": "Pomegranate",
    "pineapple": "Pineapple",
    "sapota": "Manilkara_zapota",
    "custard apple": "Sugar_apple",
    "jackfruit": "Jackfruit",
    "fig": "Fig",
    "dates": "Date_palm",
    "pear": "Pear",
    "plum": "Plum",
    "kiwi": "Kiwifruit",
    "dragon fruit": "Pitaya",
    "avocado": "Avocado",
    "wood apple": "Limonia_acidissima",
    "jamun": "Syzygium_cumini",
    "palm fruit": "Borassus_flabellifer",
    "star fruit": "Carambola",
    "tamarind": "Tamarind",
    "sugarcane": "Sugarcane",
    "strawberry": "Strawberry",
    "rose apple": "Syzygium_aqueum",
    "groundnut": "Peanut",
    "eggs": "Egg_as_food",
    "egg": "Egg_as_food",
    "milk": "Milk",
    "curd": "Dahi_(curd)",
    "paneer": "Paneer",
    "bread": "Bread",
}

# Tailored pastel color themes + minimalist vector silhouette hints for crisp offline SVG fallbacks
_COLOR_PROFILES: list[tuple[tuple[str, ...], str, str, str]] = [
    (("tomato", "strawberry", "pomegranate", "apple", "red chilli", "watermelon"), "#fff1ef", "#f8c9c2", "#d94436"),
    (("onion", "small onion", "shallot", "beetroot", "brinjal", "plum", "grapes", "jamun", "fig"), "#f9f1fa", "#e2c8ea", "#823892"),
    (("carrot", "orange", "papaya", "pumpkin", "mango", "sweet potato"), "#fff5ea", "#f8d4ac", "#dc6f19"),
    (("banana", "lemon", "corn", "pineapple", "ginger", "garlic", "potato", "muskmelon"), "#fffbe8", "#f3e3a1", "#b58511"),
    (("milk", "curd", "paneer", "cauliflower", "coconut", "radish", "egg", "eggs", "bread", "mushroom"), "#f2f7fb", "#cfe0ee", "#2e628c"),
]


def build_default_image_path(name: str, category: str = "vegetable", *, svg_only: bool = False) -> str:
    clean_name = (name or "Produce").strip() or "Produce"
    clean_cat = (category or "vegetable").strip().lower() or "vegetable"
    suffix = "&format=svg" if svg_only else ""
    return f"/api/produce-image?name={quote_plus(clean_name)}&category={quote_plus(clean_cat)}{suffix}"


def _choose_svg_palette(name: str, category: str) -> tuple[str, str, str]:
    low = (name or "").strip().lower()
    for keywords, bg, ring, accent in _COLOR_PROFILES:
        if any(k in low for k in keywords):
            return bg, ring, accent
    if (category or "").lower() == "fruits":
        return "#fff4ea", "#f4d4b4", "#c85b17"
    if (category or "").lower() == "essentials":
        return "#f2f7fb", "#cfe0ee", "#2e628c"
    return "#edf8f0", "#bfe3c8", "#1f6a44"


def _draw_produce_motif(low_name: str, category: str, accent: str) -> str:
    if "onion" in low_name or "shallot" in low_name:
        return (
            f'<ellipse cx="160" cy="108" rx="34" ry="30" fill="{accent}" opacity="0.92"/>'
            f'<path d="M160 66 C154 78 148 84 148 94 M160 66 C166 78 172 84 172 94" stroke="#ffffff" stroke-width="2.5" fill="none" opacity="0.7"/>'
            f'<path d="M160 56 L156 72 M160 54 L164 72" stroke="{accent}" stroke-width="4" stroke-linecap="round"/>'
        )
    if "tomato" in low_name or "apple" in low_name or "pomegranate" in low_name:
        return (
            f'<circle cx="160" cy="104" r="34" fill="{accent}" opacity="0.92"/>'
            f'<path d="M150 72 C156 64 164 64 170 72 C164 76 156 76 150 72 Z" fill="#2d6a48"/>'
            f'<circle cx="148" cy="92" r="7" fill="#ffffff" opacity="0.28"/>'
        )
    if "banana" in low_name:
        return (
            f'<path d="M126 116 C140 132 184 124 196 84 C188 106 154 114 126 116 Z" fill="{accent}" stroke="{accent}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    if "carrot" in low_name or "chilli" in low_name:
        return (
            f'<path d="M138 78 L184 124 C172 132 142 114 138 78 Z" fill="{accent}"/>'
            f'<path d="M138 78 C128 68 128 60 136 62 M138 78 C144 66 152 64 150 72" stroke="#2d6a48" stroke-width="4" stroke-linecap="round" fill="none"/>'
        )
    if (category or "").lower() == "fruits":
        return (
            f'<circle cx="160" cy="104" r="33" fill="{accent}" opacity="0.9"/>'
            f'<path d="M160 66 C168 58 180 62 176 72 C168 74 162 72 160 66 Z" fill="#2d6a48"/>'
            f'<circle cx="147" cy="92" r="6" fill="#ffffff" opacity="0.3"/>'
        )
    if (category or "").lower() == "essentials":
        return (
            f'<rect x="132" y="72" width="56" height="62" rx="14" fill="#ffffff" stroke="{accent}" stroke-width="4"/>'
            f'<path d="M132 96 L188 96" stroke="{accent}" stroke-width="3" opacity="0.5"/>'
        )
    # Leafy / vegetable bowl silhouette
    return (
        f'<ellipse cx="146" cy="102" rx="22" ry="28" transform="rotate(-24 146 102)" fill="{accent}" opacity="0.86"/>'
        f'<ellipse cx="174" cy="102" rx="22" ry="28" transform="rotate(24 174 102)" fill="{accent}" opacity="0.96"/>'
        f'<path d="M160 80 L160 128" stroke="#ffffff" stroke-width="2.5" opacity="0.6" stroke-linecap="round"/>'
    )


def build_produce_svg(name: str, category: str = "vegetable") -> str:
    """Return a clean, crisp SVG produce illustration for offline / zero-photo fallback."""
    clean_name = re.sub(r"\s+", " ", (name or "Fresh Produce").strip())[:40] or "Fresh Produce"
    clean_cat = (category or "vegetable").strip().lower() or "vegetable"
    bg, ring, accent = _choose_svg_palette(clean_name, clean_cat)
    motif = _draw_produce_motif(clean_name.lower(), clean_cat, accent)
    safe_label = escape(clean_name)
    safe_badge = escape(clean_cat.title())

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200" role="img" aria-label="{safe_label}">'
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{bg}"/><stop offset="100%" stop-color="{ring}" stop-opacity="0.45"/>'
        f'</linearGradient></defs>'
        f'<rect width="320" height="200" rx="18" fill="url(#bg)"/>'
        f'<circle cx="160" cy="96" r="56" fill="#ffffff" fill-opacity="0.72" stroke="{ring}" stroke-width="2"/>'
        f'{motif}'
        f'<text x="160" y="168" text-anchor="middle" font-family="system-ui,-apple-system,Segoe UI,sans-serif" font-size="16" font-weight="700" fill="#173c2c">{safe_label}</text>'
        f'<text x="160" y="186" text-anchor="middle" font-family="system-ui,-apple-system,Segoe UI,sans-serif" font-size="11" font-weight="600" fill="#52635a">{safe_badge}</text>'
        f'</svg>'
    )


def _suggest_wiki_title_via_ai(name: str) -> str | None:
    if get_active_provider() == "deterministic":
        return None
    system = (
        "Given the name of a vegetable, fruit, herb, spice, or Indian grocery item "
        "(in English, Tamil, Hindi, Tanglish, or Hinglish), reply with ONLY the exact "
        "English Wikipedia page title (for example: 'Okra', 'Eggplant', 'Moringa oleifera', 'Shallot'). "
        "Return plain text only, no quotes or punctuation."
    )
    try:
        res = generate_text(system, f"Item: {name}", max_tokens=24, temperature=0.0)
        candidate = (res.get("text") or "").strip().splitlines()[0].strip().strip('"\'.')
        if candidate and len(candidate) <= 80:
            return candidate.replace(" ", "_")
    except Exception:
        pass
    return None


def _fetch_wikipedia_thumbnail(
    title: str,
    headers: dict[str, str],
    client: httpx.Client,
) -> tuple[str | None, str]:
    slug = quote_plus(title.replace(" ", "_")).replace("%28", "(").replace("%29", ")")
    summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    resp = client.get(summary_url, headers=headers)
    if resp.status_code == 200:
        data = resp.json()
        thumb = (data.get("thumbnail") or {}).get("source") or (data.get("originalimage") or {}).get("source")
        if isinstance(thumb, str) and thumb.startswith("https://"):
            return thumb, str(data.get("title") or title)
    return None, title


def _search_wikipedia_thumbnail(
    query: str,
    headers: dict[str, str],
    client: httpx.Client,
) -> tuple[str | None, str]:
    search_url = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=query&generator=search&gsrsearch={quote_plus(query)}&gsrlimit=3"
        "&prop=pageimages&pithumbsize=400&format=json"
    )
    resp = client.get(search_url, headers=headers)
    if resp.status_code != 200:
        return None, query
    pages = (resp.json().get("query") or {}).get("pages") or {}
    for page in sorted(pages.values(), key=lambda p: p.get("index", 999)):
        thumb = (page.get("thumbnail") or {}).get("source")
        if isinstance(thumb, str) and thumb.startswith("https://"):
            return thumb, str(page.get("title") or query)
    return None, query


def fetch_produce_image_url(
    name: str,
    category: str | None = None,
    *,
    allow_live_web: bool = True,
    use_ai: bool = True,
    client_factory: Callable[..., httpx.Client] | None = None,
) -> dict[str, Any]:
    """Resolve a produce item's internet thumbnail via AI + Wikipedia, with SVG fallback."""
    resolved = resolve_produce_name(name)
    canonical = resolved["name"] or (name or "Produce").strip()
    cat = (category or resolved.get("category") or "vegetable").strip().lower() or "vegetable"
    cache_key = canonical.lower()

    default_path = build_default_image_path(canonical, cat)
    svg_fallback = build_default_image_path(canonical, cat, svg_only=True)

    now = time.time()
    with _CACHE_LOCK:
        cached = _IMAGE_CACHE.get(cache_key)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return {**cached[1], "cached": True}

    mapped_title = _WIKIPEDIA_TITLE_MAP.get(cache_key)
    ai_title = None
    if not mapped_title and use_ai:
        ai_title = _suggest_wiki_title_via_ai(canonical)

    candidates = []
    for cand in (mapped_title, ai_title, canonical.replace(" ", "_")):
        if cand and cand not in candidates:
            candidates.append(cand)

    found_url: str | None = None
    matched_title = candidates[0] if candidates else canonical
    source = "svg_fallback"

    if allow_live_web and candidates:
        headers = {"User-Agent": _WIKI_USER_AGENT}
        factory = client_factory or (lambda **kw: httpx.Client(**kw))
        try:
            with factory(timeout=3.0, follow_redirects=True) as client:
                for cand in candidates:
                    found_url, matched_title = _fetch_wikipedia_thumbnail(cand, headers, client)
                    if found_url:
                        source = "live_web"
                        break
                if not found_url:
                    search_q = f"{canonical} {cat}".strip()
                    found_url, matched_title = _search_wikipedia_thumbnail(search_q, headers, client)
                    if found_url:
                        source = "live_web"
        except Exception:
            found_url = None

    result = {
        "name": canonical,
        "category": cat,
        "image_url": found_url,
        "default_image_url": default_path,
        "svg_fallback_url": svg_fallback,
        "source": source,
        "wiki_title": matched_title,
        "cached": False,
    }
    if found_url:
        with _CACHE_LOCK:
            _IMAGE_CACHE[cache_key] = (now, result)
    return result
