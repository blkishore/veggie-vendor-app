"""Dedicated async FastAPI Agent Service with Pydantic contracts, SSE streaming,
LangGraph StateGraph copilot, and mounted MCP Streamable HTTP server."""
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import httpx
import jwt
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

# Allow importing shared modules from ../backend
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from anomaly_detector import detect_vendor_anomalies  # noqa: E402
from app import app as flask_app  # noqa: E402
from eval_harness import run_evaluation_suite  # noqa: E402
from langgraph_agent import resume_copilot, run_copilot  # noqa: E402
from mcp_server import create_mcp_server, get_mcp_http_app  # noqa: E402
from models import Vendor, db  # noqa: E402
from turso_dbapi import is_turso_url, normalize_turso_http_url  # noqa: E402

mcp_server = create_mcp_server(flask_app)
mcp_http_app = get_mcp_http_app(mcp_server)


def _async_db_url() -> str | None:
    raw = os.environ.get("DATABASE_URL", "sqlite:///veggie_app.db")
    if is_turso_url(raw):
        return None
    if raw.startswith("sqlite:///"):
        return raw.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if raw.startswith("postgresql+psycopg2://"):
        return raw.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+asyncpg://", 1)
    return raw


async_engine = None
_async_url = _async_db_url()
if _async_url:
    try:
        async_engine = create_async_engine(_async_url, future=True)
    except Exception:
        async_engine = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with flask_app.app_context():
        db.create_all()
    try:
        if os.environ.get("ENABLE_MCP_LIFESPAN", "true").lower() == "true" and hasattr(mcp_server, "session_manager"):
            async with mcp_server.session_manager.run():
                yield
        else:
            yield
    finally:
        if async_engine is not None:
            await async_engine.dispose()


app = FastAPI(
    title="Veggie Vendor AI Agent Service",
    version="2.0.0",
    lifespan=lifespan,
)
_raw_agent_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
allowed_origins = [v.strip().rstrip("/") for v in _raw_agent_origins if v.strip()]
if "*" not in allowed_origins:
    for _native_origin in ("https://localhost", "capacitor://localhost", "http://localhost", "http://localhost:5173"):
        if _native_origin not in allowed_origins:
            allowed_origins.append(_native_origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/mcp", mcp_http_app)


class AskRequest(BaseModel):
    vendor_id: int = Field(..., ge=1)
    question: str = Field(..., min_length=1, max_length=1000)
    thread_id: str | None = None


class ResumeRequest(BaseModel):
    vendor_id: int = Field(..., ge=1)
    thread_id: str = Field(..., min_length=1)
    approved: bool
    token_paid: bool = False


def _verify_vendor_jwt(authorization: str | None, vendor_id: int) -> None:
    if os.environ.get("AGENT_ALLOW_UNAUTH") == "true":
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="authorization_required")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, flask_app.config["JWT_SECRET_KEY"], algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="invalid_token") from exc
    if payload.get("role") != "vendor":
        raise HTTPException(status_code=403, detail="vendor_role_required")
    with flask_app.app_context():
        try:
            sub_id = int(payload.get("sub"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=401, detail="invalid_token") from exc
        vendor = Vendor.query.filter_by(user_id=sub_id).first()
        if not vendor or vendor.id != vendor_id:
            raise HTTPException(status_code=403, detail="forbidden")


@app.get("/health")
async def health() -> dict[str, Any]:
    async_ok = False
    raw_url = os.environ.get("DATABASE_URL", "")
    if is_turso_url(raw_url):
        base_url, embedded_token = normalize_turso_http_url(raw_url)
        token = os.environ.get("TURSO_AUTH_TOKEN", "") or embedded_token or ""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    f"{base_url}/v2/pipeline",
                    headers=headers,
                    json={"requests": [{"type": "execute", "stmt": {"sql": "SELECT 1"}}, {"type": "close"}]},
                )
            async_ok = r.status_code == 200
        except Exception:
            async_ok = False
    elif async_engine is not None:
        try:
            async with async_engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            async_ok = True
        except Exception:
            async_ok = False
    return {
        "status": "ok",
        "service": "agent_service",
        "async_db": async_ok,
        "mcp_endpoint": "/mcp",
    }


@app.post("/agent/ask")
async def ask_agent(req: AskRequest, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _verify_vendor_jwt(authorization, req.vendor_id)
    with flask_app.app_context():
        return await asyncio.to_thread(
            run_copilot, req.vendor_id, req.question, None, req.thread_id
        )


@app.post("/agent/resume")
async def resume_agent(req: ResumeRequest, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _verify_vendor_jwt(authorization, req.vendor_id)
    with flask_app.app_context():
        try:
            return await asyncio.to_thread(
                resume_copilot,
                req.thread_id,
                {"approved": req.approved, "token_paid": req.token_paid},
                None,
                req.vendor_id,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail="forbidden") from exc


@app.post("/agent/stream")
async def stream_agent(req: AskRequest, authorization: str | None = Header(default=None)):
    _verify_vendor_jwt(authorization, req.vendor_id)

    async def event_gen():
        yield f"event: step\ndata: {json.dumps({'stage': 'guard_and_route', 'message': 'Checking guardrails and routing intent...'})}\n\n"
        with flask_app.app_context():
            result = await asyncio.to_thread(
                run_copilot, req.vendor_id, req.question, None, req.thread_id
            )
        for span in result.get("trace_spans", []):
            yield f"event: trace\ndata: {json.dumps(span)}\n\n"
            await asyncio.sleep(0.01)
        if result.get("status") == "interrupted":
            yield f"event: interrupt\ndata: {json.dumps(result)}\n\n"
        else:
            yield f"event: answer\ndata: {json.dumps(result)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/agent/observability/{vendor_id}")
async def agent_observability(vendor_id: int, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _verify_vendor_jwt(authorization, vendor_id)
    with flask_app.app_context():
        anomalies = await asyncio.to_thread(detect_vendor_anomalies, vendor_id)
        eval_report = await asyncio.to_thread(run_evaluation_suite, vendor_id)
    return {"anomalies": anomalies, "evaluation": eval_report}
