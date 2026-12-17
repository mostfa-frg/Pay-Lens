"""Private service. The caller is the trusted EasyPay backend."""

import json
import logging
from collections import deque
from time import monotonic
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.receipts import require_service_auth, router
from app.core.config import Settings, get_settings
from app.services.assistant import SMS, Draft, Reply, parse_sms
from app.services.chat_security import (
    Question,
    authorize,
    admit,
    redis_store,
    public_key,
)
from app.services.chat_reports import remote, bank_client
from redis import RedisError
from time import time
from app.services.chat_graph import run_chat
from app.services.receipt_prompt import VERSION

app = FastAPI(
    title="PayLens AI", version="0.4.0", docs_url=None, redoc_url=None, openapi_url=None
)
app.include_router(router)
recent = deque()
log = logging.getLogger("uvicorn.error")


@app.middleware("http")
async def boundary(request: Request, call_next):
    start = monotonic()
    trace = uuid4().hex
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    request.state.trace = trace
    try:
        if len(request.headers.getlist("x-service-token")) > 1:
            raise HTTPException(401, "Invalid service credentials")
        require_service_auth(request.headers.get("X-Service-Token"), settings)
        while recent and recent[0] <= start - 60:
            recent.popleft()
        if (
            request.url.path != "/v1/chat"
            and len(recent) >= settings.requests_per_minute
        ):
            raise HTTPException(429, "Please retry later")
        if request.url.path != "/v1/chat":
            recent.append(start)
        if request.method == "POST":
            size = request.headers.get("content-length", "")
            if (
                not size.isascii()
                or not size.isdigit()
                or len(size) > 10
                or "transfer-encoding" in request.headers
            ):
                raise HTTPException(411, "Content-Length required")
            limit = (
                settings.max_upload_bytes + 65536
                if request.url.path == "/v1/receipts/extract"
                else 4096
                if request.url.path == "/v1/chat"
                else 262144
            )
            if int(size) > limit:
                raise HTTPException(413, "Payload too large")
        response = await call_next(request)
    except HTTPException as exc:
        response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    response.headers["X-Trace-ID"] = trace
    response.headers["Cache-Control"] = "no-store"
    log.info(
        json.dumps(
            dict(
                trace=trace,
                route=getattr(request.scope.get("route"), "name", "blocked"),
                status=response.status_code,
                ms=round((monotonic() - start) * 1000),
                model=settings.gemini_model,
                prompt=VERSION,
            )
        )
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {"detail": "Check required fields, formats and size limits."}, status_code=422
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(settings: Settings = Depends(require_service_auth)) -> dict[str, str]:
    if not settings.receipt_uploads_approved or settings.gemini_api_key in (
        "",
        "replace-with-your-key",
    ):
        raise HTTPException(503, "Receipt provider is not configured")
    return {"status": "configured"}


def chat_services(cfg: Settings = Depends(get_settings)):
    return lambda: redis_store(cfg.chat_redis_url), remote


@app.get("/ready/chat")
def chat_ready(cfg: Settings = Depends(require_service_auth)):
    try:
        public_key(cfg.chat_public_key)
        if cfg.chat_next_public_key:
            public_key(cfg.chat_next_public_key)
        redis_store(cfg.chat_redis_url).ping()
        with bank_client(cfg) as client:
            client.get("/internal/ready").raise_for_status()
        return {"status": "ready"}
    except Exception:
        raise HTTPException(503, "Chat unavailable") from None


@app.post("/v1/chat", response_model=Reply)
def chat(
    data: Question,
    request: Request,
    settings: Settings = Depends(require_service_auth),
    services=Depends(chat_services),
) -> Reply:
    ident = authorize(request, data, settings)
    get_store, transport = services
    try:
        store = get_store()
        admit(store, ident, settings)
        result = run_chat(data, ident, request, settings, transport)
        if time() >= ident.expiry or store.get(ident.session) != str(ident.owner):
            raise HTTPException(401, "Session expired")
        return result
    except (RedisError, ValueError, OSError):
        raise HTTPException(503, "Chat unavailable") from None


@app.post("/v1/messages/parse", response_model=Draft)
async def message(
    data: SMS, settings: Settings = Depends(require_service_auth)
) -> Draft:
    if not settings.sms_enabled:
        raise HTTPException(403, "SMS import is disabled")
    try:
        return parse_sms(data.text)
    except ValueError:
        raise HTTPException(
            422, "Unsupported message. Enter the expense manually."
        ) from None
