"""Signed, single-question capabilities. The issuer alone manages live sessions."""

from dataclasses import dataclass
from hashlib import sha256
from functools import lru_cache
import re
from uuid import UUID

import jwt
import redis
from cryptography.exceptions import UnsupportedAlgorithm
from fastapi import HTTPException, Request
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.services.assistant import Contract, Label


class Question(Contract):
    question: Label


@dataclass(frozen=True)
class Identity:
    owner: UUID
    sid: UUID
    nonce: UUID
    snapshot: UUID
    digest: str
    permissions: frozenset[str]
    expiry: int

    @property
    def prefix(self):
        return "chat:{" + str(self.owner) + "}:"

    @property
    def session(self):
        return self.prefix + "live:" + str(self.sid)

    @property
    def memory(self):
        return self.prefix + "context:" + str(self.sid)


def public_key(pem):
    key = load_pem_public_key(pem.encode())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError
    return key


def authorize(request: Request, data: Question, settings) -> Identity:
    headers = request.headers.getlist("authorization")
    if (
        len(headers) != 1
        or not headers[0].startswith("Bearer ")
        or len(headers[0]) > 3072
    ):
        raise HTTPException(401, "Invalid chat authorization")
    token = headers[0][7:]
    try:
        primary = public_key(settings.chat_public_key)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise HTTPException(503, "Chat unavailable") from None
    try:
        header = jwt.get_unverified_header(token)
        keys = {"current": primary}
        if settings.chat_next_public_key:
            keys["next"] = public_key(settings.chat_next_public_key)
        if header.get("typ") != "easypay-chat+jwt" or header.get("kid") not in keys:
            raise ValueError
        c = jwt.decode(
            token,
            keys[header["kid"]],
            algorithms=["EdDSA"],
            audience="paylens-chat",
            issuer="easypay",
            options={
                "strict_aud": True,
                "require": [
                    "iat",
                    "exp",
                    "sub",
                    "jti",
                    "sid",
                    "scope",
                    "question_hash",
                    "snapshot",
                    "digest",
                    "permissions",
                ],
            },
        )
        if (
            c["scope"] != "chat:read"
            or type(c["iat"]) is not int
            or type(c["exp"]) is not int
            or not 0 < c["exp"] - c["iat"] <= 60
            or c["question_hash"] != sha256(data.question.encode()).hexdigest()
            or not re.fullmatch("[a-f0-9]{64}", c["digest"])
            or not isinstance(c["permissions"], list)
            or not all(isinstance(x, str) for x in c["permissions"])
        ):
            raise ValueError
        return Identity(
            UUID(c["sub"]),
            UUID(c["sid"]),
            UUID(c["jti"]),
            UUID(c["snapshot"]),
            c["digest"],
            frozenset(c["permissions"]),
            c["exp"],
        )
    except (
        jwt.PyJWTError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
        UnsupportedAlgorithm,
    ):
        raise HTTPException(401, "Invalid chat authorization") from None


# All keys for one subject share a Redis Cluster hash slot. Never create a session here.
GATE = """
if redis.call('get',KEYS[1]) ~= ARGV[1] or redis.call('ttl',KEYS[1]) <= 0 then return 401 end
if not redis.call('set',KEYS[2],'1','EX',65,'NX') then return 401 end
if ARGV[4]=='edge' then
 for i=3,4 do
    local n=redis.call('incr',KEYS[i])
    if n==1 then redis.call('expire',KEYS[i],60) end
    if n>tonumber(ARGV[i-1]) then return 429 end
 end
end
return 200
"""


@lru_cache(maxsize=4)
def redis_store(url):
    if not url.startswith("rediss://") or "?" in url or "#" in url:
        raise HTTPException(503, "Chat unavailable")
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        ssl_cert_reqs="required",
        ssl_check_hostname=True,
    )


def admit(store, ident, cfg, layer="edge"):
    prefix = ident.prefix
    try:
        code = store.eval(
            GATE,
            4,
            ident.session,
            prefix + layer + ":" + str(ident.nonce),
            prefix + "quota",
            prefix + "quota:" + str(ident.sid),
            str(ident.owner),
            cfg.chat_user_rpm,
            cfg.chat_session_rpm,
            layer,
        )
    except redis.RedisError:
        raise HTTPException(503, "Chat unavailable") from None
    if code != 200:
        raise HTTPException(
            429 if code == 429 else 401, "Chat authorization unavailable"
        )
