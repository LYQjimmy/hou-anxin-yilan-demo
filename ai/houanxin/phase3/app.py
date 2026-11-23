"""FastAPI boundary: loopback guard, authorization, strict commands, public projections."""

from contextlib import asynccontextmanager
import json
import logging

from fastapi import Depends, FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from urllib.parse import urlsplit

from . import VERSION
from .config import DomainError, Settings
from .contracts import ClinicalCommand, ControlCommand, CreateSession, EventCommand, Login, Notice, PatientView, SessionView
from .security import COOKIE
from .service import Coordinator

CLIENT_HEADER = "houanxin-local-v1"


def create_app(settings=None, predictor=None):
    settings = settings or Settings()
    @asynccontextmanager
    async def lifespan(app):
        app.state.service = Coordinator(settings, predictor)
        try:
            yield
        finally:
            app.state.service.close()

    app = FastAPI(title="候安心本機合成門診 API", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins), allow_credentials=True,
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization", "X-HouAnxin-Client"], max_age=600)

    @app.middleware("http")
    async def local_boundary(request, call_next):
        origin = request.headers.get("origin")
        local = settings.environment == "local"
        if local and (request.url.hostname != "127.0.0.1" or not request.client or request.client.host not in {"127.0.0.1", "::1"}):
            return JSONResponse({"error": {"code": "LOOPBACK_ONLY", "message": "此服務僅提供本機模擬展示"}}, status_code=403)
        if local and any(header in request.headers for header in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip")):
            return JSONResponse({"error": {"code": "PROXY_NOT_SUPPORTED", "message": "本機模式不接受轉送身分標頭"}}, status_code=403)
        if not local:
            expected = urlsplit(settings.public_origin).netloc
            # The service must only be reachable behind Render's TLS ingress.
            # Forwarded client IP is never used for authorization.
            probe = request.method == "GET" and request.url.path == "/api/health"
            if request.headers.get("host") != expected or (not probe and request.url.scheme != "https" and request.headers.get("x-forwarded-proto") != "https"):
                return JSONResponse({"error":{"code":"HTTPS_HOST_REQUIRED","message":"請使用設定的 HTTPS 展示網址"}}, status_code=403)
            if request.url.path.startswith(("/api/hospital", "/api/simulation", "/api/auth")) and not settings.management_enabled:
                return JSONResponse({"error":{"code":"MANAGEMENT_DISABLED","message":"測試環境管理操作尚未開放"}}, status_code=503)
        if origin is not None and origin not in settings.origins:
            return JSONResponse({"error": {"code": "UNTRUSTED_ORIGIN", "message": "不允許此來源存取本機資料"}}, status_code=403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if not local and origin != settings.public_origin:
                return JSONResponse({"error":{"code":"ORIGIN_REQUIRED","message":"操作需要可信任的同源網頁"}}, status_code=403)
            if request.headers.get("x-houanxin-client") != CLIENT_HEADER:
                return JSONResponse({"error": {"code": "CLIENT_HEADER_REQUIRED", "message": "缺少本機操作標頭"}}, status_code=403)
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                length = 65537
            if length > 65536:
                return JSONResponse({"error": {"code": "BODY_TOO_LARGE", "message": "操作內容過大"}}, status_code=413)
            # Do not trust Content-Length alone (including chunked requests).
            size, chunks = 0, []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 65536:
                    return JSONResponse({"error":{"code":"BODY_TOO_LARGE","message":"操作內容過大"}}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not local:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request, error):
        return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Pydantic's default error 'input' can contain a submitted login token.
        return JSONResponse({"error": {"code": "VALIDATION_ERROR", "message": "輸入欄位、狀態版本或事件參數不符合 API 契約",
                                       "fields": [list(item["loc"]) for item in error.errors()]}}, status_code=422)

    def service(request: Request):
        return request.app.state.service

    def authorize(capability):
        def dependency(request: Request, coordinator=Depends(service)):
            with coordinator.lock:
                return coordinator.auth.authenticate(request, capability)
        return dependency

    hospital = authorize("hospital")
    simulation = authorize("simulation")

    @app.get("/api/health")
    def health(coordinator=Depends(service)):
        with coordinator.lock:
            coordinator.store.db.execute("SELECT COUNT(*) FROM sessions").fetchone()
        return {"service": "houanxin-phase3", "version": VERSION, "data_origin": "synthetic", "models": coordinator.predictor.status,
                "api_mode": "loopback-only" if settings.environment == "local" else "synthetic-staging", "clock_owner": "python-backend"}

    @app.post("/api/auth/login")
    def login(body: Login, response: Response, coordinator=Depends(service)):
        with coordinator.lock:
            cookie, principal = coordinator.auth.login(body.role, body.token.get_secret_value())
        response.set_cookie(COOKIE, cookie, httponly=True, samesite="strict", secure=settings.environment == "staging", max_age=28800, path="/api")
        return {"role": principal.role, "actor": principal.actor, "data_origin": "synthetic"}

    @app.get("/api/auth/me")
    def whoami(principal=Depends(hospital)):
        return {"role": principal.role, "actor": principal.actor}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response, principal=Depends(hospital), coordinator=Depends(service)):
        with coordinator.lock:
            coordinator.auth.logout(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/api")
        return {"logged_out": True}

    @app.get("/api/clinics")
    def clinics(coordinator=Depends(service)):
        return {"clinics": coordinator.catalog(), "data_origin": "synthetic"}

    @app.get("/api/sessions", response_model=list[SessionView])
    def sessions(clinic_id: str | None = Query(default=None, max_length=80), coordinator=Depends(service)):
        return coordinator.sessions(clinic_id)

    @app.get("/api/sessions/{session_id}", response_model=SessionView)
    def session(session_id: str, coordinator=Depends(service)):
        return coordinator.view(session_id)

    @app.get("/api/sessions/{session_id}/patients/{ticket}", response_model=PatientView)
    def patient(session_id: str, ticket: int = Path(ge=1, le=999), coordinator=Depends(service)):
        found = next((p for p in coordinator.view(session_id)["patients"] if p["ticket"] == ticket), None)
        if found is None:
            raise DomainError("PATIENT_NOT_FOUND", "此場次沒有這個掛號號碼", 404)
        return found

    @app.get("/api/sessions/{session_id}/notifications", response_model=list[Notice])
    def notifications(session_id: str, coordinator=Depends(service)):
        return coordinator.view(session_id)["notices"]

    @app.post("/api/hospital/sessions/{session_id}/commands")
    def hospital_command(session_id: str, body: ClinicalCommand, principal=Depends(hospital), coordinator=Depends(service)):
        return coordinator.mutate(session_id, principal, "hospital", body)

    @app.get("/api/hospital/sessions/{session_id}/history")
    def hospital_history(session_id: str, principal=Depends(hospital), coordinator=Depends(service)):
        return {"events": coordinator.event_log(session_id), "data_origin": "synthetic"}

    @app.post("/api/simulation/sessions")
    def create_session(body: CreateSession, principal=Depends(simulation), coordinator=Depends(service)):
        return coordinator.create_session(body.clinic_id, body.scenario, body.seed, principal.actor, str(body.command_id))

    @app.post("/api/simulation/sessions/{session_id}/control")
    def control(session_id: str, body: ControlCommand, principal=Depends(simulation), coordinator=Depends(service)):
        return coordinator.mutate(session_id, principal, "control", body)

    @app.post("/api/simulation/sessions/{session_id}/events")
    def inject(session_id: str, body: EventCommand, principal=Depends(simulation), coordinator=Depends(service)):
        return coordinator.mutate(session_id, principal, "events", body)

    @app.get("/api/simulation/sessions/{session_id}/events")
    def events(session_id: str, limit: int = Query(default=100, ge=1, le=1000), principal=Depends(simulation), coordinator=Depends(service)):
        with coordinator.lock:
            if coordinator._slot(session_id)["owner"] != principal.actor:
                raise DomainError("FORBIDDEN", "只能讀取自己場次的完整紀錄", 403)
            return {"events": coordinator.event_log(session_id, limit), "data_origin": "synthetic"}

    @app.get("/api/simulation/sessions/{session_id}/analysis")
    def analysis(session_id: str, principal=Depends(simulation), coordinator=Depends(service)):
        with coordinator.lock:
            if coordinator._slot(session_id)["owner"] != principal.actor:
                raise DomainError("FORBIDDEN", "只能分析自己的場次", 403)
            return coordinator.analysis(session_id)

    @app.get("/api/simulation/sessions/{session_id}/replay-check")
    def replay_check(session_id: str, principal=Depends(simulation), coordinator=Depends(service)):
        return coordinator.replay_check(session_id, principal)

    @app.get("/api/simulation/sessions/{session_id}/export")
    def export(session_id: str, principal=Depends(simulation), coordinator=Depends(service)):
        payload = coordinator.export(session_id, principal)
        return Response(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="houanxin-{session_id}-{payload["session"]["generation"]}.json"'})

    if settings.static_dir:
        app.mount("/assets", StaticFiles(directory=settings.static_dir / "assets"), name="assets")

        @app.get("/")
        @app.get("/hospital")
        @app.get("/simulation")
        def frontend():
            return FileResponse(settings.static_dir / "index.html", media_type="text/html")

        @app.get("/robots.txt")
        def robots():
            return Response("User-agent: *\nDisallow: /\n", media_type="text/plain")
    return app
