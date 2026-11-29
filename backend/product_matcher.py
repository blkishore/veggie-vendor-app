"""
Fuzzy free-text product matching.

This keeps the app fully offline and lightweight by using a pure-Python
character similarity heuristic instead of depending on heavy ML packages
(scikit-learn / FAISS). It still handles common buyer typos and
romanized variants well enough for a real operational MVP.
"""
from difflib import SequenceMatcher
import re


def _normalize(text: str) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").lower(), flags=re.UNICODE).strip()


_QTY_WITH_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(kilograms?|kilogram|kgs?|kilos?|gms?|grams?|gm|g|dozens?|dozen|bunches?|bunch|kattu|pieces?|pcs?|pc|nos|units?|unit|count|liters?|litres?|l|packs?|pkt|trays?|tray|கிலோ|கிராம்|கட்டு|டஜன்|பீஸ்|किलो|ग्राम|गड्डी|दर्जन|पीस)?",
    re.IGNORECASE | re.UNICODE,
)


def _normalize_qty_and_unit(val: float, raw_unit: str | None) -> tuple[float, str | None]:
    u = (raw_unit or "").strip().lower()
    if not u:
        return val, None
    if u in {"g", "gm", "gms", "gram", "grams", "கிராம்", "ग्राम"}:
        return round(max(val / 1000.0, 0.05), 3), "kg"
    if u in {"dozen", "dozens", "டஜன்", "दर्जन"}:
        return round(val * 12, 2), "piece"
    if u in {"kg", "kgs", "kilo", "kilos", "kilogram", "kilograms", "கிலோ", "किलो"}:
        return val, "kg"
    if u in {"bunch", "bunches", "kattu", "கட்டு", "गड्डी"}:
        return val, "bunch"
    if u in {"piece", "pieces", "pc", "pcs", "nos", "unit", "units", "count", "பீஸ்", "पीस"}:
        return val, "piece"
    if u in {"pack", "packs", "pkt", "tray", "trays"}:
        return val, "pack"
    if u in {"l", "liter", "litre", "liters", "litres"}:
        return val, "liter"
    return val, None


def _extract_quantity_hint(chunk: str) -> float | None:
    """Pull a normalized numeric quantity hint (e.g. '500g' -> 0.5, '1 dozen' -> 12)."""
    match = _QTY_WITH_UNIT_RE.search(chunk or "")
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    if value <= 0:
        return None
    qty, _ = _normalize_qty_and_unit(value, match.group(2))
    return qty


def _extract_unit_hint(chunk: str) -> str | None:
    """Extract normalized unit hint from a chunk when present."""
    match = _QTY_WITH_UNIT_RE.search(chunk or "")
    if not match or not match.group(2):
        return None
    _, unit = _normalize_qty_and_unit(float(match.group(1)), match.group(2))
    return unit


class ProductMatcher:
    def __init__(self, products: list[dict]):
        """products: list of dicts with id, name, common_spellings
        (comma-separated Latin-script aliases)."""
        self.products = products

    def _score_product(self, query_text: str, product: dict) -> float:
        query = _normalize(query_text)
        if not query:
            return 0.0

        aliases = [
            product.get("name", ""),
            product.get("name_ta", "") or "",
            product.get("name_hi", "") or "",
        ] + (
            [alias.strip() for alias in (product.get("common_spellings")
                                         or "").split(",") if alias.strip()]
        )

        best_score = 0.0
        for alias in aliases:
            alias_text = _normalize(alias)
            if not alias_text:
                continue

            if alias_text == query:
                return 1.0

            if alias_text in query or query in alias_text:
                best_score = max(best_score, 0.8)

            ratio = SequenceMatcher(None, query, alias_text).ratio()
            if ratio > best_score:
                best_score = ratio

            q_tokens = set(query.split())
            a_tokens = set(alias_text.split())
            if q_tokens and a_tokens:
                overlap = len(q_tokens & a_tokens) / \
                    max(len(q_tokens | a_tokens), 1)
                best_score = max(best_score, overlap)

        return round(best_score, 3)

    def match(self, query_text: str, top_k: int = 3) -> list[dict]:
        results = []
        for product in self.products:
            confidence = self._score_product(query_text, product)
            if confidence > 0:
                results.append({"product": product, "confidence": confidence})

        results.sort(key=lambda item: item["confidence"], reverse=True)
        return results[:top_k]

    def parse_list(self, free_text: str, min_confidence: float = 0.35) -> list[dict]:
        """Split a buyer's raw message on commas/newlines and match each
        chunk independently. E.g. 'thakkali 2kg, ulli konjam' -> two matches."""
        chunks = [c.strip() for c in free_text.replace(
            "\n", ",").split(",") if c.strip()]
        matched = []
        for chunk in chunks:
            best = self.match(chunk, top_k=1)
            quantity_hint = _extract_quantity_hint(chunk)
            unit_hint = _extract_unit_hint(chunk)
            if best and best[0]["confidence"] >= min_confidence:
                matched.append({
                    "input_text": chunk,
                    "quantity_hint": quantity_hint,
                    "unit_hint": unit_hint or best[0]["product"].get("unit") or "kg",
                    **best[0],
                })
            else:
                matched.append({
                    "input_text": chunk,
                    "quantity_hint": quantity_hint,
                    "unit_hint": unit_hint,
                    "product": None,
                    "confidence": 0,
                })
        return matched
