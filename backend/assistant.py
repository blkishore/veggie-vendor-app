"""Tool-using Vendor Assistant backed by local analytics + optional Ollama LLM."""
from collections import defaultdict
from datetime import date, timedelta
import json
import os
import urllib.request

from demand_prediction import build_procurement_list
from models import DailyStock


def tool_profit_summary(vendor_id: int, target_date: date) -> dict:
    entries = DailyStock.query.filter_by(vendor_id=vendor_id, stock_date=target_date).all()
    total_cost = round(sum(e.cost_total for e in entries), 2)
    total_revenue = round(sum(e.revenue_total for e in entries), 2)
    total_profit = round(total_revenue - total_cost, 2)
    sorted_items = sorted(entries, key=lambda e: e.profit, reverse=True)
    return {
        "date": target_date.isoformat(),
        "total_cost": total_cost,
        "total_revenue": total_revenue,
        "total_profit": total_profit,
        "item_count": len(entries),
        "top_item": sorted_items[0].to_dict() if sorted_items else None,
        "worst_item": sorted_items[-1].to_dict() if sorted_items else None,
    }


def tool_wastage_report(vendor_id: int, end_date: date, days: int = 7) -> dict:
    start_date = end_date - timedelta(days=days - 1)
    entries = (
        DailyStock.query.filter(
            DailyStock.vendor_id == vendor_id,
            DailyStock.stock_date >= start_date,
            DailyStock.stock_date <= end_date,
        ).all()
    )
    by_product: dict[str, dict] = defaultdict(
        lambda: {"product": "", "unsold_qty": 0.0, "unsold_cost": 0.0, "profit": 0.0}
    )
    for e in entries:
        name = e.product.name if e.product else f"Product #{e.product_id}"
        rec = by_product[name]
        rec["product"] = name
        rec["unsold_qty"] = round(rec["unsold_qty"] + e.unsold_qty, 2)
        rec["unsold_cost"] = round(rec["unsold_cost"] + e.unsold_qty * e.unit_cost, 2)
        rec["profit"] = round(rec["profit"] + e.profit, 2)

    ranked = sorted(by_product.values(), key=lambda r: -r["unsold_cost"])
    return {
        "window_days": days,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_unsold_cost": round(sum(r["unsold_cost"] for r in ranked), 2),
        "items": ranked,
    }


def tool_procurement_plan(vendor_id: int, target_date: date) -> dict:
    items = build_procurement_list(vendor_id, target_date)
    return {
        "date": target_date.isoformat(),
        "items": items[:10],
    }


def _try_ollama(question: str, context_data: dict) -> str | None:
    ollama_url = os.environ.get("OLLAMA_URL", "").strip()
    if not ollama_url:
        return None
    model = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:3b")
    prompt = (
        "You are a concise, practical assistant for a local produce vendor. "
        "Answer the vendor's question using ONLY the JSON tool data below. "
        "Use INR (₹) for currency.\n\n"
        f"Tool data:\n{json.dumps(context_data, ensure_ascii=False)}\n\n"
        f"Vendor question: {question}"
    )
    body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        f"{ollama_url.rstrip('/')}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            text = (payload.get("response") or "").strip()
            return text or None
    except Exception:
        return None


def answer_vendor_question(vendor_id: int, question: str, ref_date: date | None = None) -> dict:
    today = ref_date or date.today()
    tomorrow = today + timedelta(days=1)
    q = (question or "").lower()

    tools_used: list[str] = []
    data: dict = {}

    wants_wastage = any(k in q for k in ("waste", "wastage", "lost", "loss", "unsold", "spoil"))
    wants_tomorrow = any(k in q for k in ("tomorrow", "buy", "procure", "stock", "plan", "onion", "tomato"))
    wants_profit = any(k in q for k in ("today", "profit", "revenue", "sale", "sold", "how did", "best"))

    if not (wants_wastage or wants_tomorrow or wants_profit):
        wants_profit = wants_wastage = wants_tomorrow = True

    if wants_profit:
        tools_used.append("get_profit_summary")
        data["today_summary"] = tool_profit_summary(vendor_id, today)
    if wants_wastage:
        tools_used.append("get_wastage_report")
        data["wastage_report"] = tool_wastage_report(vendor_id, today, days=7)
    if wants_tomorrow:
        tools_used.append("get_procurement_list")
        data["tomorrow_procurement"] = tool_procurement_plan(vendor_id, tomorrow)

    llm_answer = _try_ollama(question, data)
    if llm_answer:
        return {
            "answer": llm_answer,
            "tools_used": tools_used,
            "data": data,
            "engine": "ollama",
        }

    # Deterministic grounded composition from tool outputs
    parts: list[str] = []
    if "today_summary" in data:
        s = data["today_summary"]
        if s["item_count"] == 0:
            parts.append(f"No stock or sales entries are logged yet for {s['date']}.")
        else:
            top = s["top_item"]
            parts.append(
                f"For {s['date']}, revenue is ₹{s['total_revenue']} against ₹{s['total_cost']} cost "
                f"(net profit ₹{s['total_profit']}). Top item: {top['product']} (₹{top['profit']} profit)."
            )

    if "wastage_report" in data:
        w = data["wastage_report"]
        if not w["items"] or w["total_unsold_cost"] == 0:
            parts.append("No unsold wastage cost was recorded over the last 7 days.")
        else:
            worst = w["items"][0]
            parts.append(
                f"Over the last {w['window_days']} days, unsold stock totaled ₹{w['total_unsold_cost']} at cost; "
                f"highest wastage was {worst['product']} ({worst['unsold_qty']} unsold, ₹{worst['unsold_cost']} cost)."
            )

    if "tomorrow_procurement" in data:
        p = data["tomorrow_procurement"]["items"]
        if not p:
            parts.append("No procurement suggestions are available for tomorrow yet.")
        else:
            top3 = ", ".join(
                f"{row['product']} ({row['recommended_purchase_qty']} {row['unit']}: "
                f"{row['pre_ordered_qty']} pre-ordered + {row['predicted_walkin_qty']} walk-in [{row['model_type']}])"
                for row in p[:3]
            )
            parts.append(f"Top recommendations for {tomorrow.isoformat()}: {top3}.")

    return {
        "answer": " ".join(parts),
        "tools_used": tools_used,
        "data": data,
        "engine": "local_analytics",
    }
