"""EasyPay signs a short-lived assertion for one exact question and snapshot."""

from hashlib import sha256
from uuid import UUID

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from fastapi import HTTPException, Request
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.services.assistant import Contract, Label


class Question(Contract):
    question: Label


def authorize(request: Request, data: Question, settings) -> tuple[UUID, UUID]:
    headers = request.headers.getlist("authorization")
    if (
        len(headers) != 1
        or not headers[0].startswith("Bearer ")
        or len(headers[0]) > 2048
    ):
        raise HTTPException(401, "Invalid chat authorization")
    try:
        key = load_pem_public_key(settings.chat_public_key.encode())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise HTTPException(503, "Chat unavailable") from None
    try:
        claims = jwt.decode(
            headers[0][7:],
            key,
            algorithms=["EdDSA"],
            audience="paylens-chat",
            issuer="easypay",
            options={
                "strict_aud": True,
                "require": ["iat", "exp", "sub", "scope", "question_hash", "snapshot"],
            },
        )
        if (
            claims["scope"] != "chat:read"
            or type(claims["iat"]) is not int
            or type(claims["exp"]) is not int
            or not 0 < claims["exp"] - claims["iat"] <= 60
            or claims["question_hash"] != sha256(data.question.encode()).hexdigest()
        ):
            raise ValueError
        return UUID(claims["sub"]), UUID(claims["snapshot"])
    except (
        jwt.PyJWTError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise HTTPException(401, "Invalid chat authorization") from None
