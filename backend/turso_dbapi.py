"""Pure-Python DB-API 2.0 driver for Turso (libSQL) over the Hrana v2 HTTP pipeline API.

Designed as a drop-in `module=` for SQLAlchemy's SQLite dialect so Flask-SQLAlchemy
and SQLAlchemy work against remote Turso databases without native Rust/C wheels.
"""
from __future__ import annotations

import base64
from datetime import date, datetime
import math
import re
import sqlite3
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

apilevel = "2.0"
threadsafety = 3
paramstyle = "qmark"
sqlite_version_info = (3, 45, 0)

Warning = sqlite3.Warning
Error = sqlite3.Error
InterfaceError = sqlite3.InterfaceError
DatabaseError = sqlite3.DatabaseError
DataError = sqlite3.DataError
OperationalError = sqlite3.OperationalError
IntegrityError = sqlite3.IntegrityError
InternalError = sqlite3.InternalError
ProgrammingError = sqlite3.ProgrammingError
NotSupportedError = sqlite3.NotSupportedError

_WRITE_KEYWORDS = {"INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "ALTER", "DROP"}
_COMMENT_PREFIX_RE = re.compile(r"^(?:\s|--[^\n]*\n|/\*.*?\*/)+", re.DOTALL)

_CLIENT_CACHE: dict[tuple[str, str], httpx.Client] = {}
_CLIENT_CACHE_LOCK = threading.Lock()


def normalize_turso_http_url(raw_url: str) -> tuple[str, str | None]:
    """Convert a libsql://, sqlite+libsql://, or https:// URL into (base_http_url, auth_token)."""
    url = (raw_url or "").strip()
    if url.startswith("sqlite+libsql://"):
        url = "https://" + url[len("sqlite+libsql://"):]
    elif url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    token = query.get("authToken", [None])[0]
    base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return base, token


def is_turso_url(raw_url: str | None) -> bool:
    """Return True if raw_url targets a Turso/libSQL HTTP endpoint."""
    url = (raw_url or "").strip().lower()
    return url.startswith(("libsql://", "sqlite+libsql://"))


def _get_http_client(base_url: str, auth_token: str) -> httpx.Client:
    key = (base_url, auth_token)
    with _CLIENT_CACHE_LOCK:
        client = _CLIENT_CACHE.get(key)
        if client is None or client.is_closed:
            headers = {"Content-Type": "application/json"}
            if auth_token:
                headers["Authorization"] = f"Bearer {auth_token}"
            client = httpx.Client(headers=headers, timeout=20.0)
            _CLIENT_CACHE[key] = client
        return client


def _encode_arg(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return {"type": "null"}
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, (datetime, date)):
        return {"type": "text", "value": value.isoformat()}
    if isinstance(value, str):
        return {"type": "text", "value": value}
    return {"type": "text", "value": str(value)}


def _decode_cell(cell: dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "text":
        return cell["value"]
    if ctype == "blob":
        return base64.b64decode(cell["base64"])
    return cell.get("value")


def _first_sql_keyword(sql: str) -> str:
    cleaned = _COMMENT_PREFIX_RE.sub("", sql or "").lstrip()
    if not cleaned:
        return ""
    return cleaned.split(None, 1)[0].rstrip(";").upper()


def _raise_turso_error(err: dict[str, Any]) -> None:
    msg = err.get("message") or str(err)
    lower = msg.lower()
    if "constraint" in lower or "unique" in lower or "foreign key" in lower:
        raise IntegrityError(msg)
    if "syntax" in lower or "no such table" in lower or "no such column" in lower:
        raise OperationalError(msg)
    raise OperationalError(msg)


def _build_stmt(sql: str, parameters: Any = None) -> dict[str, Any]:
    stmt: dict[str, Any] = {"sql": sql}
    if parameters is None:
        return stmt
    if isinstance(parameters, dict):
        if parameters:
            stmt["named_args"] = [
                {"name": str(k).lstrip(":@$"), "value": _encode_arg(v)}
                for k, v in parameters.items()
            ]
    else:
        params_list = list(parameters)
        if params_list:
            stmt["args"] = [_encode_arg(v) for v in params_list]
    return stmt


class Cursor:
    """DB-API 2.0 cursor backed by Turso's Hrana v2 pipeline."""

    def __init__(self, connection: Connection):
        self._conn = connection
        self.description: list[tuple[Any, ...]] | None = None
        self.rowcount: int = -1
        self.lastrowid: int | None = None
        self.arraysize: int = 1
        self._rows: list[tuple[Any, ...]] = []
        self._idx: int = 0
        self._closed: bool = False

    def _ensure_open(self) -> None:
        if self._closed or self._conn._closed:
            raise ProgrammingError("Cannot operate on a closed cursor or connection.")

    def execute(self, sql: str, parameters: Any = ()) -> Cursor:
        self._ensure_open()
        result = self._conn._execute_stmt(_build_stmt(sql, parameters), sql)
        self._populate_result(result)
        return self

    def executemany(self, sql: str, seq_of_parameters: Any) -> Cursor:
        self._ensure_open()
        stmts = [_build_stmt(sql, params) for params in seq_of_parameters]
        if not stmts:
            self.description = None
            self.rowcount = 0
            self._rows = []
            self._idx = 0
            return self
        last_result = self._conn._execute_many_stmts(stmts, sql)
        self._populate_result(last_result)
        self.rowcount = sum(
            max(int(r.get("affected_row_count") or 0), 0) for r in self._conn._last_many_results
        )
        return self

    def _populate_result(self, result: dict[str, Any] | None) -> None:
        self._rows = []
        self._idx = 0
        if not result:
            self.description = None
            self.rowcount = -1
            self.lastrowid = None
            return
        cols = result.get("cols") or []
        if cols:
            self.description = [
                (col.get("name"), None, None, None, None, None, None) for col in cols
            ]
        else:
            self.description = None
        raw_rows = result.get("rows") or []
        self._rows = [tuple(_decode_cell(cell) for cell in row) for row in raw_rows]
        affected = result.get("affected_row_count")
        self.rowcount = -1 if cols else (int(affected) if affected is not None else -1)
        last_id = result.get("last_insert_rowid")
        self.lastrowid = int(last_id) if last_id is not None else None

    def fetchone(self) -> tuple[Any, ...] | None:
        self._ensure_open()
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchmany(self, size: int | None = None) -> list[tuple[Any, ...]]:
        self._ensure_open()
        count = self.arraysize if size is None else size
        if count <= 0:
            return []
        batch = self._rows[self._idx:self._idx + count]
        self._idx += len(batch)
        return batch

    def fetchall(self) -> list[tuple[Any, ...]]:
        self._ensure_open()
        rest = self._rows[self._idx:]
        self._idx = len(self._rows)
        return rest

    def close(self) -> None:
        self._closed = True

    def __iter__(self):
        return self

    def __next__(self) -> tuple[Any, ...]:
        row = self.fetchone()
        if row is None:
            raise StopIteration
        return row


class Connection:
    """DB-API 2.0 connection backed by Turso's Hrana v2 HTTP pipeline API."""

    def __init__(self, url: str, auth_token: str = "", isolation_level: str | None = ""):
        base_url, embedded_token = normalize_turso_http_url(url)
        self._base_url = base_url
        self._pipeline_url = f"{base_url}/v2/pipeline"
        self._stream_url = self._pipeline_url
        self._auth_token = auth_token or embedded_token or ""
        self._client = _get_http_client(base_url, self._auth_token)
        self.isolation_level: str | None = isolation_level
        self._baton: str | None = None
        self._in_tx: bool = False
        self._closed: bool = False
        self._last_many_results: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def _post_pipeline(self, requests: list[dict[str, Any]], use_stream: bool) -> dict[str, Any]:
        target_url = self._stream_url if use_stream else self._pipeline_url
        payload: dict[str, Any] = {"requests": requests}
        if use_stream and self._baton:
            payload["baton"] = self._baton

        try:
            resp = self._client.post(target_url, json=payload)
        except httpx.HTTPError as exc:
            raise OperationalError(f"Turso HTTP request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise OperationalError(f"Turso HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        for item in data.get("results", []):
            if item.get("type") == "error":
                _raise_turso_error(item.get("error") or {})
        return data

    def _reset_stream(self) -> None:
        self._baton = None
        self._stream_url = self._pipeline_url
        self._in_tx = False

    def _update_stream(self, data: dict[str, Any]) -> None:
        self._baton = data.get("baton")
        base_url = data.get("base_url")
        if base_url:
            self._stream_url = f"{base_url.rstrip('/')}/v2/pipeline"
        self._in_tx = bool(self._baton)

    def _execute_stmt(self, stmt: dict[str, Any], sql: str) -> dict[str, Any] | None:
        with self._lock:
            if self._closed:
                raise ProgrammingError("Cannot operate on a closed connection.")
            kw = _first_sql_keyword(sql)
            if kw in {"COMMIT", "END"}:
                if self._in_tx:
                    self._post_pipeline(
                        [{"type": "execute", "stmt": stmt}, {"type": "close"}],
                        use_stream=True,
                    )
                    self._reset_stream()
                return None
            if kw == "ROLLBACK":
                if self._in_tx:
                    self._post_pipeline(
                        [{"type": "execute", "stmt": stmt}, {"type": "close"}],
                        use_stream=True,
                    )
                    self._reset_stream()
                return None
            if kw == "BEGIN":
                if not self._in_tx:
                    data = self._post_pipeline([{"type": "execute", "stmt": stmt}], use_stream=False)
                    self._update_stream(data)
                    return data["results"][0]["response"].get("result")
                data = self._post_pipeline([{"type": "execute", "stmt": stmt}], use_stream=True)
                self._update_stream(data)
                return data["results"][0]["response"].get("result")

            if self._in_tx:
                data = self._post_pipeline([{"type": "execute", "stmt": stmt}], use_stream=True)
                self._update_stream(data)
                return data["results"][0]["response"].get("result")

            if self.isolation_level is not None and kw in _WRITE_KEYWORDS:
                data = self._post_pipeline(
                    [
                        {"type": "execute", "stmt": {"sql": "BEGIN"}},
                        {"type": "execute", "stmt": stmt},
                    ],
                    use_stream=False,
                )
                self._update_stream(data)
                return data["results"][1]["response"].get("result")

            data = self._post_pipeline(
                [{"type": "execute", "stmt": stmt}, {"type": "close"}],
                use_stream=False,
            )
            return data["results"][0]["response"].get("result")

    def _execute_many_stmts(self, stmts: list[dict[str, Any]], sql: str) -> dict[str, Any] | None:
        with self._lock:
            if self._closed:
                raise ProgrammingError("Cannot operate on a closed connection.")
            kw = _first_sql_keyword(sql)
            reqs = [{"type": "execute", "stmt": s} for s in stmts]

            if self._in_tx:
                data = self._post_pipeline(reqs, use_stream=True)
                self._update_stream(data)
                results = [r["response"].get("result") or {} for r in data["results"]]
                self._last_many_results = results
                return results[-1] if results else None

            if self.isolation_level is not None and kw in _WRITE_KEYWORDS:
                data = self._post_pipeline(
                    [{"type": "execute", "stmt": {"sql": "BEGIN"}}, *reqs],
                    use_stream=False,
                )
                self._update_stream(data)
                results = [r["response"].get("result") or {} for r in data["results"][1:]]
                self._last_many_results = results
                return results[-1] if results else None

            data = self._post_pipeline([*reqs, {"type": "close"}], use_stream=False)
            results = [r["response"].get("result") or {} for r in data["results"][:-1]]
            self._last_many_results = results
            return results[-1] if results else None

    def cursor(self) -> Cursor:
        if self._closed:
            raise ProgrammingError("Cannot operate on a closed connection.")
        return Cursor(self)

    def executescript(self, sql: str) -> Cursor:
        """Execute a multi-statement SQL script sequentially on one pipeline connection."""
        cur = self.cursor()
        statements: list[str] = []
        buf: list[str] = []
        in_single = False
        in_double = False
        i = 0
        n = len(sql)
        while i < n:
            ch = sql[i]
            nxt = sql[i + 1] if i + 1 < n else ""
            if in_single:
                buf.append(ch)
                if ch == "'" and nxt == "'":
                    buf.append(nxt)
                    i += 2
                    continue
                if ch == "'":
                    in_single = False
            elif in_double:
                buf.append(ch)
                if ch == '"' and nxt == '"':
                    buf.append(nxt)
                    i += 2
                    continue
                if ch == '"':
                    in_double = False
            elif ch == "'":
                in_single = True
                buf.append(ch)
            elif ch == '"':
                in_double = True
                buf.append(ch)
            elif ch == ";":
                part = "".join(buf).strip()
                if part:
                    statements.append(part)
                buf = []
            else:
                buf.append(ch)
            i += 1
        trailing = "".join(buf).strip()
        if trailing:
            statements.append(trailing)
        if statements:
            cur._ensure_open()
            last_result = self._execute_many_stmts(
                [{"sql": s} for s in statements],
                statements[0],
            )
            cur._populate_result(last_result)
        return cur

    def commit(self) -> None:
        with self._lock:
            if self._closed or not self._in_tx:
                return
            try:
                self._post_pipeline(
                    [
                        {"type": "execute", "stmt": {"sql": "COMMIT"}},
                        {"type": "close"},
                    ],
                    use_stream=True,
                )
            finally:
                self._reset_stream()

    def rollback(self) -> None:
        with self._lock:
            if self._closed or not self._in_tx:
                return
            try:
                self._post_pipeline(
                    [
                        {"type": "execute", "stmt": {"sql": "ROLLBACK"}},
                        {"type": "close"},
                    ],
                    use_stream=True,
                )
            except Exception:
                pass
            finally:
                self._reset_stream()

    def create_function(self, *_args, **_kwargs) -> None:
        """No-op compatibility shim for SQLAlchemy's SQLite on_connect hooks."""

    def close(self) -> None:
        if self._closed:
            return
        self.rollback()
        self._closed = True


def connect(
    _database: str = ":memory:",
    *,
    url: str = "",
    auth_token: str = "",
    isolation_level: str | None = "",
    **_kwargs,
) -> Connection:
    """Open a DB-API 2.0 connection to a Turso database."""
    if not url:
        raise ValueError("Turso database URL is required.")
    return Connection(url=url, auth_token=auth_token, isolation_level=isolation_level)
