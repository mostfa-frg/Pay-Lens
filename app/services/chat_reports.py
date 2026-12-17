"""No filesystem or DB credentials in the AI runtime. Only one fixed bank endpoint."""

import ssl
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException
from app.services.assistant import Reply
from app.services.privacy import private
import re


def bank_client(cfg):
    url = urlsplit(cfg.chat_bank_url)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.path not in ("", "/")
        or url.query
        or url.fragment
    ):
        raise ValueError
    tls = ssl.create_default_context(cafile=cfg.chat_ca)
    tls.load_cert_chain(cfg.chat_cert, cfg.chat_key)
    return httpx.Client(
        base_url=cfg.chat_bank_url,
        trust_env=False,
        follow_redirects=False,
        timeout=4,
        verify=tls,
    )


def remote(request, data, cfg):
    with bank_client(cfg) as client:
        r = client.post(
            "/internal/read",
            json=data.model_dump(),
            headers={"Authorization": request.headers["authorization"]},
        )
        if r.status_code in (401, 403, 409, 429):
            raise HTTPException(r.status_code, "Request unavailable")
        r.raise_for_status()
        return r.json()


def report(request, data, cfg, ident, tool, transport):
    result = transport(request, data, cfg)
    if (
        result["owner"] != str(ident.owner)
        or result["nonce"] != str(ident.nonce)
        or result["snapshot"] != str(ident.snapshot)
        or result["tool"] != tool
    ):
        raise ValueError
    reply = Reply.model_validate(result["reply"])
    if (
        reply.status != "answered"
        or reply.request is not None
        or reply.navigation is not None
        or len(reply.answer) > 16000
        or any(
            private(re.sub(r"^20[0-9]{2}-[0-9]{2}(?:-[0-9]{2})?\s+", "", line))
            for line in reply.answer.splitlines()
        )
        or reply.source not in {"EasyPay/monthly-report", "EasyPay/" + tool}
    ):
        raise ValueError
    return reply
