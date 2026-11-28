"""Three-tier Text-to-SQL engine:
1. Alias matching (exact/phrase shortcuts)
2. Semantic intent registry (similarity threshold -> parameterized SQL)
3. Schema-context LLM-generated SQL with strict read-only + :vendor_id guardrails
"""
from sqlalchemy import text

from knowledge_rag import compute_text_embedding
from llm_provider import generate_text
from models import db
from pii_guard import detect_prompt_injection, mask_pii, validate_readonly_sql

SCHEMA_CONTEXT = """
Tables (all queries MUST filter by :vendor_id):
- daily_stock(id, vendor_id, product_id, stock_date, purchased_qty, unit_cost, sold_qty, unit_price)
- products(id, name, name_ta, name_hi, unit, category)
- orders(id, vendor_id, buyer_id, total_amount, mode, status, created_at)
- order_items(id, order_id, product_id, quantity, unit_price)
- demand_requests(id, buyer_id, vendor_id, product_id, quantity, requested_for_date, status, payment_status)
- transactions(id, vendor_id, buyer_id, amount, mode, timestamp)
"""

INTENT_REGISTRY = [
    {
        "name": "top_selling_products",
        "aliases": ["top selling", "best selling", "most sold", "highest revenue product"],
        "description": "Which products sold the most quantity and revenue overall",
        "sql": (
            "SELECT p.name AS product, ROUND(SUM(ds.sold_qty), 2) AS total_sold, "
            "ROUND(SUM(ds.sold_qty * ds.unit_price), 2) AS total_revenue "
            "FROM daily_stock ds JOIN products p ON p.id = ds.product_id "
            "WHERE ds.vendor_id = :vendor_id "
            "GROUP BY p.id, p.name ORDER BY total_revenue DESC LIMIT 10"
        ),
    },
    {
        "name": "profit_by_product",
        "aliases": ["profit by product", "product profit", "most profitable", "margin per item"],
        "description": "Compare total cost, revenue, and net profit per vegetable",
        "sql": (
            "SELECT p.name AS product, "
            "ROUND(SUM(ds.purchased_qty * ds.unit_cost), 2) AS total_cost, "
            "ROUND(SUM(ds.sold_qty * ds.unit_price), 2) AS total_revenue, "
            "ROUND(SUM(ds.sold_qty * ds.unit_price) - SUM(ds.purchased_qty * ds.unit_cost), 2) AS net_profit "
            "FROM daily_stock ds JOIN products p ON p.id = ds.product_id "
            "WHERE ds.vendor_id = :vendor_id "
            "GROUP BY p.id, p.name ORDER BY net_profit DESC LIMIT 10"
        ),
    },
    {
        "name": "highest_unsold_wastage",
        "aliases": ["most wastage", "unsold stock", "spoiled most", "wasted money", "wasted the most", "leftover"],
        "description": "Products with the highest unsold quantity and wasted purchase cost",
        "sql": (
            "SELECT p.name AS product, "
            "ROUND(SUM(CASE WHEN ds.purchased_qty > ds.sold_qty THEN ds.purchased_qty - ds.sold_qty ELSE 0 END), 2) AS unsold_qty, "
            "ROUND(SUM(CASE WHEN ds.purchased_qty > ds.sold_qty THEN (ds.purchased_qty - ds.sold_qty) * ds.unit_cost ELSE 0 END), 2) AS wasted_cost "
            "FROM daily_stock ds JOIN products p ON p.id = ds.product_id "
            "WHERE ds.vendor_id = :vendor_id "
            "GROUP BY p.id, p.name ORDER BY wasted_cost DESC LIMIT 10"
        ),
    },
    {
        "name": "payment_mode_breakdown",
        "aliases": ["upi vs cash", "payment breakdown", "transactions summary", "how much upi", "cash collected"],
        "description": "Total payment transactions grouped by UPI vs cash mode",
        "sql": (
            "SELECT mode, COUNT(id) AS txn_count, ROUND(SUM(amount), 2) AS total_amount "
            "FROM transactions WHERE vendor_id = :vendor_id "
            "GROUP BY mode ORDER BY total_amount DESC LIMIT 10"
        ),
    },
    {
        "name": "order_status_counts",
        "aliases": ["order status", "pending orders", "fulfilled orders", "order breakdown"],
        "description": "Count and value of customer orders grouped by status and pickup/delivery mode",
        "sql": (
            "SELECT status, mode, COUNT(id) AS order_count, ROUND(SUM(total_amount), 2) AS total_value "
            "FROM orders WHERE vendor_id = :vendor_id "
            "GROUP BY status, mode ORDER BY order_count DESC LIMIT 10"
        ),
    },
    {
        "name": "upcoming_preorder_totals",
        "aliases": ["preorder totals", "demand totals", "pending preorders", "tomorrow preorders"],
        "description": "Pre-ordered quantities by product and requested pickup date",
        "sql": (
            "SELECT p.name AS product, dr.requested_for_date, ROUND(SUM(dr.quantity), 2) AS qty, dr.status "
            "FROM demand_requests dr JOIN products p ON p.id = dr.product_id "
            "WHERE dr.vendor_id = :vendor_id AND dr.status != 'cancelled' "
            "GROUP BY p.name, dr.requested_for_date, dr.status ORDER BY dr.requested_for_date DESC LIMIT 20"
        ),
    },
]


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _match_tier1_alias(question: str) -> dict | None:
    q = (question or "").lower()
    for intent in INTENT_REGISTRY:
        if any(alias in q for alias in intent["aliases"]):
            return intent
    return None


def _match_tier2_semantic(question: str, threshold: float = 0.22) -> tuple[dict | None, float]:
    q_emb = compute_text_embedding(question)
    best_intent = None
    best_score = 0.0
    for intent in INTENT_REGISTRY:
        text_repr = f"{intent['name'].replace('_', ' ')} {intent['description']} {' '.join(intent['aliases'])}"
        score = _cosine(q_emb, compute_text_embedding(text_repr))
        if score > best_score:
            best_score = score
            best_intent = intent
    if best_intent and best_score >= threshold:
        return best_intent, round(best_score, 3)
    return None, round(best_score, 3)


def _tier3_llm_sql(question: str) -> str | None:
    system = (
        "Generate a single read-only SQLite/PostgreSQL SELECT query answering the question using ONLY this schema. "
        "Mandatory: filter the primary table by vendor_id = :vendor_id and include LIMIT 25. Return ONLY raw SQL, no markdown.\n"
        + SCHEMA_CONTEXT
    )
    resp = generate_text(system, question, max_tokens=200, temperature=0.0)
    raw = (resp.get("text") or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`").replace("sql\n", "", 1).strip()
    return raw or None


def run_three_tier_text_to_sql(question: str, vendor_id: int) -> dict:
    """Resolve a natural-language analytics question across Tiers 1 → 2 → 3 safely."""
    masked_q, _ = mask_pii(question)
    if detect_prompt_injection(masked_q):
        return {
            "ok": False,
            "tier": "guardrail_blocked",
            "error": "Query blocked by safety guardrails.",
            "rows": [],
            "sql": None,
        }

    chosen_sql = None
    tier = None
    intent_name = None
    similarity = 1.0

    # Tier 1: Alias matching
    t1 = _match_tier1_alias(masked_q)
    if t1:
        chosen_sql = t1["sql"]
        tier = "tier1_alias"
        intent_name = t1["name"]

    # Tier 2: Semantic intent registry
    if not chosen_sql:
        t2, similarity = _match_tier2_semantic(masked_q)
        if t2:
            chosen_sql = t2["sql"]
            tier = "tier2_semantic_registry"
            intent_name = t2["name"]

    # Tier 3: LLM-generated SQL with schema context
    if not chosen_sql:
        llm_sql = _tier3_llm_sql(masked_q)
        if llm_sql:
            chosen_sql = llm_sql
            tier = "tier3_llm_sql"
            intent_name = "ad_hoc_llm"

    if not chosen_sql:
        return {
            "ok": False,
            "tier": "unmatched",
            "error": "Could not map question to a supported analytical query.",
            "rows": [],
            "sql": None,
        }

    valid, reason = validate_readonly_sql(chosen_sql, required_vendor_param=True)
    if not valid:
        return {
            "ok": False,
            "tier": "guardrail_blocked",
            "error": reason,
            "rows": [],
            "sql": chosen_sql,
        }

    result = db.session.execute(text(chosen_sql), {"vendor_id": vendor_id})
    columns = list(result.keys())
    rows = [dict(zip(columns, row)) for row in result.fetchmany(50)]
    return {
        "ok": True,
        "tier": tier,
        "intent": intent_name,
        "similarity": similarity,
        "sql": chosen_sql,
        "columns": columns,
        "rows": rows,
    }
