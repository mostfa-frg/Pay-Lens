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
from app.services.chat_security import Question, authorize
from app.services.chat_graph import run_chat
from app.services.receipt_prompt import VERSION

app = FastAPI(
    title="PayLens AI", version="0.3.0", docs_url=None, redoc_url=None, openapi_url=None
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
        if len(recent) >= settings.requests_per_minute:
            raise HTTPException(429, "Please retry later")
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


@app.post("/v1/chat", response_model=Reply)
def chat(
    data: Question, request: Request, settings: Settings = Depends(require_service_auth)
) -> Reply:
    owner, snapshot = authorize(request, data, settings)
    return run_chat(data.question, owner, snapshot, settings.chat_reports_dir)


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
