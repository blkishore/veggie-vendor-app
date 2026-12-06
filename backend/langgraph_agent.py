"""LangGraph StateGraph Vendor Copilot with typed Pydantic state, intent routing,
deterministic tool sub-paths, Hybrid RAG, 3-tier Text-to-SQL, PII masking,
checkpoint persistence, and human-in-the-loop interrupt()/resume."""
from datetime import date, timedelta
import os
import sqlite3
import time
from typing import Any, Literal
import uuid

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from anomaly_detector import detect_vendor_anomalies
from demand_prediction import build_procurement_list
from knowledge_rag import hybrid_search
from llm_provider import generate_text
from models import DailyStock, DemandRequest, db
from pii_guard import detect_prompt_injection, mask_dict, mask_pii
from text_to_sql import run_three_tier_text_to_sql


class CopilotState(BaseModel):
    vendor_id: int
    question: str
    masked_question: str = ""
    ref_date_iso: str = ""
    intent: Literal[
        "profit",
        "wastage_anomaly",
        "procurement_rag",
        "text_to_sql",
        "bulk_confirm_hitl",
        "overview",
    ] = "overview"
    tool_outputs: dict[str, Any] = Field(default_factory=dict)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)
    sql_result: dict[str, Any] | None = None
    pending_action: dict[str, Any] | None = None
    approval_result: dict[str, Any] | None = None
    answer: str = ""
    engine: str = "deterministic"
    tools_used: list[str] = Field(default_factory=list)
    trace_spans: list[dict[str, Any]] = Field(default_factory=list)
    pii_redactions: dict[str, int] = Field(default_factory=dict)
    blocked: bool = False


def _trace(state: CopilotState, node: str, t0: float, detail: str = "") -> list[dict[str, Any]]:
    spans = list(state.trace_spans)
    spans.append({
        "node": node,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "detail": detail,
    })
    return spans


def _parse_ref_date(state: CopilotState) -> date:
    if state.ref_date_iso:
        return date.fromisoformat(state.ref_date_iso)
    return date.today()


def _node_guard_and_route(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    masked_q, redactions = mask_pii(state.question)
    if detect_prompt_injection(masked_q):
        return {
            "masked_question": masked_q,
            "pii_redactions": redactions,
            "blocked": True,
            "answer": "That request triggered safety guardrails and was blocked.",
            "trace_spans": _trace(state, "guard_and_route", t0, "blocked"),
        }

    q = masked_q.lower()
    has_wastage = any(k in q for k in ("waste", "wastage", "anomal", "spoil", "unsold", "lost", "spike"))
    has_procure = any(k in q for k in ("tomorrow", "buy", "procure", "store", "fresh", "shelf life", "how to keep"))
    has_profit = any(k in q for k in ("today", "profit", "revenue", "how did", "sales"))

    if any(k in q for k in ("confirm all", "approve preorder", "approve pending", "confirm pending", "lock preorder")):
        intent = "bulk_confirm_hitl"
    elif any(k in q for k in ("top ", "breakdown", "compare", "sql", "upi vs cash", "most profitable", "order breakdown", "by product", "by mode", "profit by")):
        intent = "text_to_sql"
    elif (has_wastage and has_procure) or (has_profit and (has_wastage or has_procure)):
        intent = "overview"
    elif has_wastage:
        intent = "wastage_anomaly"
    elif has_procure:
        intent = "procurement_rag"
    elif has_profit:
        intent = "profit"
    else:
        intent = "overview"

    return {
        "masked_question": masked_q,
        "pii_redactions": redactions,
        "intent": intent,
        "trace_spans": _trace(state, "guard_and_route", t0, f"intent={intent}"),
    }


def _route_edge(state: CopilotState) -> str:
    if state.blocked:
        return "blocked_end"
    return state.intent


def _node_profit(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    today = _parse_ref_date(state)
    entries = DailyStock.query.filter_by(vendor_id=state.vendor_id, stock_date=today).all()
    total_cost = round(sum(e.cost_total for e in entries), 2)
    total_revenue = round(sum(e.revenue_total for e in entries), 2)
    total_profit = round(total_revenue - total_cost, 2)
    top = max(entries, key=lambda e: e.profit).to_dict() if entries else None

    outputs = dict(state.tool_outputs)
    outputs["today_summary"] = {
        "date": today.isoformat(),
        "total_cost": total_cost,
        "total_revenue": total_revenue,
        "total_profit": total_profit,
        "item_count": len(entries),
        "top_item": top,
    }
    tools = list(state.tools_used) + ["get_profit_summary"]
    return {
        "tool_outputs": outputs,
        "tools_used": tools,
        "trace_spans": _trace(state, "profit_node", t0, f"items={len(entries)}"),
    }


def _node_wastage_anomaly(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    today = _parse_ref_date(state)
    start = today - timedelta(days=6)
    entries = DailyStock.query.filter(
        DailyStock.vendor_id == state.vendor_id,
        DailyStock.stock_date >= start,
        DailyStock.stock_date <= today,
    ).all()
    by_product: dict[str, dict[str, float]] = {}
    for e in entries:
        name = e.product.name if e.product else f"Product #{e.product_id}"
        rec = by_product.setdefault(name, {"product": name, "unsold_qty": 0.0, "unsold_cost": 0.0})
        rec["unsold_qty"] = round(rec["unsold_qty"] + e.unsold_qty, 2)
        rec["unsold_cost"] = round(rec["unsold_cost"] + e.unsold_qty * e.unit_cost, 2)

    ranked = sorted(by_product.values(), key=lambda x: -x["unsold_cost"])
    anomalies = detect_vendor_anomalies(state.vendor_id, ref_date=today)
    citations = hybrid_search(state.masked_question or "reduce spoilage wastage", top_k=2)

    outputs = dict(state.tool_outputs)
    outputs["wastage_report"] = {
        "total_unsold_cost": round(sum(r["unsold_cost"] for r in ranked), 2),
        "items": ranked[:5],
        "anomalies": anomalies[:3],
    }
    tools = list(state.tools_used) + ["get_wastage_report", "detect_anomalies", "hybrid_rag"]
    return {
        "tool_outputs": outputs,
        "rag_citations": citations,
        "tools_used": tools,
        "trace_spans": _trace(state, "wastage_anomaly_node", t0, f"anomalies={len(anomalies)}"),
    }


def _node_procurement_rag(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    today = _parse_ref_date(state)
    tomorrow = today + timedelta(days=1)
    plan = build_procurement_list(state.vendor_id, tomorrow)
    citations = hybrid_search(state.masked_question, top_k=3)

    outputs = dict(state.tool_outputs)
    outputs["tomorrow_procurement"] = {
        "date": tomorrow.isoformat(),
        "items": plan[:6],
    }
    tools = list(state.tools_used) + ["get_procurement_list", "hybrid_rag"]
    return {
        "tool_outputs": outputs,
        "rag_citations": citations,
        "tools_used": tools,
        "trace_spans": _trace(state, "procurement_rag_node", t0, f"plan={len(plan)}"),
    }


def _node_text_to_sql(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    sql_res = run_three_tier_text_to_sql(state.masked_question, state.vendor_id)
    outputs = dict(state.tool_outputs)
    outputs["sql_analytics"] = sql_res
    tools = list(state.tools_used) + [f"text_to_sql({sql_res.get('tier')})"]
    return {
        "tool_outputs": outputs,
        "sql_result": sql_res,
        "tools_used": tools,
        "trace_spans": _trace(state, "text_to_sql_node", t0, f"ok={sql_res.get('ok')}"),
    }


def _node_bulk_confirm_hitl(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    today = _parse_ref_date(state)
    tomorrow = today + timedelta(days=1)
    pending = DemandRequest.query.filter_by(
        vendor_id=state.vendor_id,
        requested_for_date=tomorrow,
        status="pending",
    ).all()

    if not pending:
        return {
            "approval_result": {"confirmed_count": 0, "message": f"No pending pre-orders for {tomorrow.isoformat()}."},
            "tools_used": list(state.tools_used) + ["list_pending_preorders"],
            "trace_spans": _trace(state, "bulk_confirm_hitl_node", t0, "none_pending"),
        }

    preview_items = [
        {
            "id": req.id,
            "product": req.product.name if req.product else None,
            "quantity": req.quantity,
            "requested_for_date": req.requested_for_date.isoformat(),
        }
        for req in pending
    ]
    decision = interrupt({
        "type": "approve_preorder_batch",
        "requested_for_date": tomorrow.isoformat(),
        "count": len(pending),
        "items": preview_items,
        "prompt": f"Approve confirming {len(pending)} pending pre-order(s) for {tomorrow.isoformat()}?",
    })

    approved = bool(isinstance(decision, dict) and decision.get("approved"))
    token_paid = bool(isinstance(decision, dict) and decision.get("token_paid"))
    confirmed_ids = []
    if approved:
        for req in pending:
            req.status = "confirmed"
            if token_paid:
                req.payment_status = "token_paid"
            confirmed_ids.append(req.id)
        db.session.commit()

    return {
        "pending_action": {"count": len(pending), "items": preview_items},
        "approval_result": {
            "approved": approved,
            "confirmed_count": len(confirmed_ids),
            "confirmed_ids": confirmed_ids,
        },
        "tools_used": list(state.tools_used) + ["hitl_confirm_preorders"],
        "trace_spans": _trace(state, "bulk_confirm_hitl_node", t0, f"approved={approved}"),
    }


def _node_overview(state: CopilotState) -> dict[str, Any]:
    p = _node_profit(state)
    w_state = state.model_copy(update=p)
    w = _node_wastage_anomaly(w_state)
    pr_state = w_state.model_copy(update=w)
    pr = _node_procurement_rag(pr_state)
    return {
        "tool_outputs": pr["tool_outputs"],
        "rag_citations": pr["rag_citations"],
        "tools_used": pr["tools_used"],
        "trace_spans": pr["trace_spans"],
    }


def _node_synthesize(state: CopilotState) -> dict[str, Any]:
    t0 = time.perf_counter()
    safe_outputs = mask_dict(state.tool_outputs)

    # Try external LLM if configured; otherwise deterministic synthesis
    llm_resp = generate_text(
        system_prompt=(
            "You are a concise market assistant for a local vegetable vendor. "
            "Answer strictly from the provided JSON tool outputs and RAG citations. Use INR (₹)."
        ),
        user_prompt=f"Question: {state.masked_question}\nData: {safe_outputs}\nCitations: {state.rag_citations}",
        max_tokens=300,
    )
    if llm_resp.get("text"):
        return {
            "answer": llm_resp["text"],
            "engine": llm_resp["provider"],
            "trace_spans": _trace(state, "synthesize", t0, llm_resp["provider"]),
        }

    parts: list[str] = []
    if state.approval_result is not None:
        ar = state.approval_result
        if ar.get("message"):
            parts.append(ar["message"])
        elif ar.get("approved"):
            parts.append(f"Confirmed {ar['confirmed_count']} pending pre-order(s) after your approval.")
        else:
            parts.append("Cancelled bulk pre-order confirmation — no changes were made.")

    if "today_summary" in state.tool_outputs:
        s = state.tool_outputs["today_summary"]
        if s["item_count"] == 0:
            parts.append(f"No stock or sales entries are logged yet for {s['date']}.")
        else:
            top = s["top_item"]
            parts.append(
                f"For {s['date']}, revenue is ₹{s['total_revenue']} vs ₹{s['total_cost']} cost "
                f"(net profit ₹{s['total_profit']}). Top item: {top['product']} (₹{top['profit']} profit)."
            )

    if "wastage_report" in state.tool_outputs:
        w = state.tool_outputs["wastage_report"]
        if w["items"] and w["total_unsold_cost"] > 0:
            worst = w["items"][0]
            parts.append(
                f"7-day unsold stock totaled ₹{w['total_unsold_cost']} at cost; "
                f"highest wastage was {worst['product']} ({worst['unsold_qty']} unsold, ₹{worst['unsold_cost']} cost)."
            )
        else:
            parts.append("No unsold wastage cost recorded in the last 7 days.")
        if w.get("anomalies"):
            parts.append(f"Anomaly alert: {w['anomalies'][0]['message']}")

    if "tomorrow_procurement" in state.tool_outputs:
        items = state.tool_outputs["tomorrow_procurement"]["items"]
        if items:
            top3 = ", ".join(
                f"{r['product']} ({r['recommended_purchase_qty']} {r['unit']}: "
                f"{r['pre_ordered_qty']} pre-ordered + {r['predicted_walkin_qty']} walk-in [{r['model_type']}])"
                for r in items[:3]
            )
            parts.append(f"Top recommendations for {state.tool_outputs['tomorrow_procurement']['date']}: {top3}.")
        else:
            parts.append("No procurement recommendations for tomorrow yet.")

    if state.sql_result is not None:
        sr = state.sql_result
        if sr.get("ok") and sr["rows"]:
            summary_rows = "; ".join(
                ", ".join(f"{k}={v}" for k, v in row.items()) for row in sr["rows"][:5]
            )
            parts.append(f"Analytics ({sr['tier']}): {summary_rows}.")
        elif sr.get("ok"):
            parts.append(f"Query ran ({sr['tier']}), but returned 0 rows.")
        else:
            parts.append(sr.get("error") or "Unable to answer that SQL query.")

    if state.rag_citations:
        top_cit = state.rag_citations[0]
        parts.append(f"Tip ({top_cit['title']}): {top_cit['content']}")

    return {
        "answer": " ".join(parts) or "Everything looks up to date.",
        "engine": "langgraph_local",
        "trace_spans": _trace(state, "synthesize", t0, "deterministic"),
    }


def _build_checkpointer(sqlite_path: str | None = None):
    if sqlite_path:
        try:
            parent_dir = os.path.dirname(os.path.abspath(sqlite_path))
            os.makedirs(parent_dir, exist_ok=True)
            conn = sqlite3.connect(sqlite_path, timeout=30.0, check_same_thread=False)
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA journal_mode=WAL")
            checkpointer = SqliteSaver(conn)
            checkpointer.setup()
            return checkpointer
        except (OSError, sqlite3.Error):
            return MemorySaver()
    return MemorySaver()


_DEFAULT_CHECKPOINTER = _build_checkpointer(
    os.environ.get("COPILOT_CHECKPOINT_DB")
    or os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "instance",
        "copilot_checkpoints.sqlite",
    )
)


def compile_copilot_graph(checkpointer=None):
    builder = StateGraph(CopilotState)
    builder.add_node("guard_and_route", _node_guard_and_route)
    builder.add_node("profit_node", _node_profit)
    builder.add_node("wastage_anomaly_node", _node_wastage_anomaly)
    builder.add_node("procurement_rag_node", _node_procurement_rag)
    builder.add_node("text_to_sql_node", _node_text_to_sql)
    builder.add_node("bulk_confirm_hitl_node", _node_bulk_confirm_hitl)
    builder.add_node("overview_node", _node_overview)
    builder.add_node("synthesize", _node_synthesize)

    builder.add_edge(START, "guard_and_route")
    builder.add_conditional_edges(
        "guard_and_route",
        _route_edge,
        {
            "blocked_end": END,
            "profit": "profit_node",
            "wastage_anomaly": "wastage_anomaly_node",
            "procurement_rag": "procurement_rag_node",
            "text_to_sql": "text_to_sql_node",
            "bulk_confirm_hitl": "bulk_confirm_hitl_node",
            "overview": "overview_node",
        },
    )
    for node_name in (
        "profit_node",
        "wastage_anomaly_node",
        "procurement_rag_node",
        "text_to_sql_node",
        "bulk_confirm_hitl_node",
        "overview_node",
    ):
        builder.add_edge(node_name, "synthesize")
    builder.add_edge("synthesize", END)

    return builder.compile(checkpointer=checkpointer or _DEFAULT_CHECKPOINTER)


_GRAPH = compile_copilot_graph()


def _format_graph_result(result: dict[str, Any], thread_id: str) -> dict[str, Any]:
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        payload = interrupts[0].value if hasattr(interrupts[0], "value") else interrupts[0]
        return {
            "status": "interrupted",
            "thread_id": thread_id,
            "interrupt": payload,
            "answer": payload.get("prompt", "Approval required before continuing."),
            "tools_used": result.get("tools_used", []),
            "trace_spans": result.get("trace_spans", []),
            "engine": "langgraph_hitl",
        }
    return {
        "status": "completed",
        "thread_id": thread_id,
        "intent": result.get("intent"),
        "answer": result.get("answer", ""),
        "tools_used": result.get("tools_used", []),
        "rag_citations": result.get("rag_citations", []),
        "sql_result": result.get("sql_result"),
        "data": result.get("tool_outputs", {}),
        "trace_spans": result.get("trace_spans", []),
        "pii_redactions": result.get("pii_redactions", {}),
        "engine": result.get("engine", "langgraph_local"),
    }


def run_copilot(
    vendor_id: int,
    question: str,
    ref_date: date | None = None,
    thread_id: str | None = None,
    graph=None,
) -> dict[str, Any]:
    tid = thread_id or uuid.uuid4().hex
    compiled = graph or _GRAPH
    initial = CopilotState(
        vendor_id=vendor_id,
        question=question,
        ref_date_iso=(ref_date or date.today()).isoformat(),
    )
    result = compiled.invoke(initial, config={"configurable": {"thread_id": tid}})
    return _format_graph_result(result, tid)


def resume_copilot(
    thread_id: str,
    decision: dict[str, Any],
    graph=None,
    expected_vendor_id: int | None = None,
) -> dict[str, Any]:
    compiled = graph or _GRAPH
    config = {"configurable": {"thread_id": thread_id}}
    if expected_vendor_id is not None:
        snapshot = compiled.get_state(config)
        values = getattr(snapshot, "values", None) or {}
        if not values or int(values.get("vendor_id", -1)) != int(expected_vendor_id):
            raise PermissionError("thread does not belong to this vendor")
    result = compiled.invoke(
        Command(resume=decision),
        config=config,
    )
    return _format_graph_result(result, thread_id)
