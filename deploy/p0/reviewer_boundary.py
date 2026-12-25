"""Additional server boundary for the public synthetic competition demonstration.

The original role checks and queue validation still run. A private Sites gateway
credential grants access only to three seeded synthetic sessions. Rate limits
survive process restarts in the same existing SQLite/PostgreSQL store.
"""
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import re
import time
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

DEMO_SESSIONS = frozenset({"demo-green-field", "demo-peace-united", "demo-morning-light"})
PRIVATE_ROUTE = re.compile(r"^/api/(hospital|simulation)/sessions/([a-z-]+)/([a-z-]+)$")
PRIVATE_READS = {("hospital", "history"), ("simulation", "events"), ("simulation", "analysis"), ("simulation", "replay-check")}
PRIVATE_WRITES = {("hospital", "commands"), ("simulation", "control"), ("simulation", "events")}


def gateway_token(simulation_token):
    return hmac.new(simulation_token.encode(), b"houanxin-public-gateway-v1", hashlib.sha256).hexdigest()


def error(code, message, status):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def consume_budget(store, reset=False, now=None):
    now = time.time() if now is None else now
    limits = [("write-minute", int(now // 60), 30), ("write-day", int(now // 86400), 1000)]
    if reset:
        limits.append(("reset-day", int(now // 86400), 20))
    with store.transaction() as db:
        values = []
        for key, period, limit in limits:
            row = db.execute("SELECT period,count FROM reviewer_limits WHERE key=?", (key,)).fetchone()
            count = row[1] if row is not None and row[0] == period else 0
            if count >= limit:
                return False
            values.append((key, period, count + 1))
        for value in values:
            db.execute("INSERT INTO reviewer_limits VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET period=excluded.period,count=excluded.count", value)
    return True


class ReviewerBoundary(BaseHTTPMiddleware):
    def __init__(self, app, token):
        super().__init__(app)
        if len(token) < 48:
            raise ValueError("Gateway credential is missing")
        self.token = token

    async def dispatch(self, request, call_next):
        path = request.url.path
        if not path.startswith(("/api/hospital", "/api/simulation", "/api/auth")):
            return await call_next(request)
        supplied = request.headers.get("x-houanxin-gateway", "")
        if not hmac.compare_digest(supplied.encode(), self.token.encode()):
            return error("REVIEWER_GATEWAY_REQUIRED", "此操作僅能透過受限展示網站執行", 403)
        match = PRIVATE_ROUTE.fullmatch(path)
        if not match or match[2] not in DEMO_SESSIONS:
            return error("DEMO_SCOPE_ONLY", "僅能操作指定的合成展示場次", 403)
        category, session_id, action = match.groups()
        pair = (category, action)
        if request.method == "GET" and pair in PRIVATE_READS:
            return await call_next(request)
        if request.method != "POST" or pair not in PRIVATE_WRITES:
            return error("DEMO_SCOPE_ONLY", "此操作不在展示授權範圍內", 403)
        size, chunks = 0, []
        async for chunk in request.stream():
            size += len(chunk)
            if size > 16384:
                return error("BODY_TOO_LARGE", "操作內容過大", 413)
            chunks.append(chunk)
        request._body = b"".join(chunks)
        try:
            body = json.loads(request._body)
            if not isinstance(body, dict):
                raise ValueError()
        except (ValueError, UnicodeDecodeError):
            return error("INVALID_JSON", "操作內容不是有效的 JSON 物件", 422)
        reset = category == "simulation" and action == "control" and body.get("operation") == "reset"
        seconds = body.get("seconds", 1)
        if action == "control" and body.get("operation") == "step" and (type(seconds) not in {int, float} or seconds not in {1, 5, 10, 30, 60}):
            return error("DEMO_STEP_LIMIT", "公開展示每次最多推進 60 秒", 422)
        service = request.app.state.service
        with service.lock:
            slot = service._slot(session_id)
            if reset and slot["generation"] >= 20:
                return error("DEMO_RESET_LIMIT", "此展示場次已達重設上限，請使用其他情境", 429)
            if not consume_budget(service.store, reset):
                return error("DEMO_RATE_LIMIT", "展示操作過於頻繁，請稍後再試", 429)
        return await call_next(request)


def install_guard(app, token):
    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(instance):
        async with previous(instance):
            service = instance.state.service
            with service.lock, service.store.transaction() as db:
                db.execute("CREATE TABLE IF NOT EXISTS reviewer_limits(key TEXT PRIMARY KEY,period BIGINT NOT NULL,count BIGINT NOT NULL CHECK(count>=0))")
            yield

    app.router.lifespan_context = lifespan
    app.add_middleware(ReviewerBoundary, token=token)
    return app
