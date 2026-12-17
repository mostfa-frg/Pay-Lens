"""Bank-side only. Serve on a private mTLS listener with a dedicated DB principal."""

import json
import os
from contextlib import closing
from datetime import datetime
from time import time
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis import RedisError
from app.core.config import get_settings
from app.services.chat_security import Question, authorize, redis_store, admit
from app.services.intents import classify, TOOLS
from bank.projection import Projection
from bank.tools import analytics

api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@api.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


def verify_policy(db):
    policy = (
        db.cursor()
        .execute("""
        SELECT 1 FROM sys.security_policies AS p
        JOIN sys.security_predicates AS f ON f.object_id=p.object_id
        WHERE p.object_id=OBJECT_ID(N'chat.only_owner') AND p.is_enabled=1
          AND f.target_object_id=OBJECT_ID(N'chat.Projections')
          AND f.predicate_type_desc=N'FILTER'
    """)
        .fetchone()
    )
    if not policy:
        raise ValueError("Row policy unavailable")


def load_sql(ident):
    import pyodbc

    pyodbc.pooling = False
    with closing(
        pyodbc.connect(os.environ["BANK_REPORT_DSN"], timeout=3, autocommit=True)
    ) as db:
        db.timeout = 3
        verify_policy(db)
        cur = db.cursor()
        cur.execute(
            "EXEC sys.sp_set_session_context @key=N'owner', @value=?, @read_only=1",
            str(ident.owner),
        )
        cur.execute(
            "SELECT payload FROM chat.Projections WHERE owner=? AND snapshot=?",
            str(ident.owner),
            str(ident.snapshot),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError
        return Projection.model_validate_json(row[0])


def execute(request, data, cfg, store, loader):
    ident = authorize(request, data, cfg)
    admit(store, ident, cfg, "bank")
    plan = classify(data.question)
    if plan.tool not in TOOLS or plan.tool not in ident.permissions:
        raise HTTPException(403, "Tool unavailable")
    try:
        prior = (
            json.loads(store.get(ident.memory) or "null")
            if plan.tool == "follow"
            else None
        )
        if plan.tool == "follow" and (
            not prior or prior["tool"] not in ident.permissions
        ):
            raise ValueError
        today = datetime.now(ZoneInfo("Africa/Cairo")).date()
        p = loader(ident)
        p.verify(ident, today)
        reply, context = analytics(p, plan, today, prior)
        if time() >= ident.expiry or store.get(ident.session) != str(ident.owner):
            raise HTTPException(401, "Session expired")
        if context:
            # Never persist text, amounts, labels or transaction identifiers.
            store.eval(
                "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('set',KEYS[2],ARGV[2],'EX',180) end",
                2,
                ident.session,
                ident.memory,
                str(ident.owner),
                json.dumps(context),
            )
        return dict(
            owner=str(ident.owner),
            nonce=str(ident.nonce),
            snapshot=str(ident.snapshot),
            tool=plan.tool,
            reply=reply.model_dump(),
        )
    except HTTPException:
        raise
    except RedisError:
        raise HTTPException(503, "Service unavailable") from None
    except Exception:
        # Do not expose projection or database diagnostics.
        raise HTTPException(409, "Report unavailable") from None


@api.post("/internal/read")
def read(request: Request, data: Question):
    cfg = get_settings()
    return JSONResponse(
        execute(request, data, cfg, redis_store(cfg.chat_redis_url), load_sql),
        headers={"Cache-Control": "no-store"},
    )


@api.get("/internal/ready")
def ready():
    try:
        import pyodbc

        pyodbc.pooling = False
        with closing(pyodbc.connect(os.environ["BANK_REPORT_DSN"], timeout=3)) as db:
            verify_policy(db)
            db.cursor().execute("SELECT TOP 0 payload FROM chat.Projections")
        redis_store(get_settings().chat_redis_url).ping()
        return {"ready": True}
    except Exception:
        raise HTTPException(503, "Unavailable") from None
