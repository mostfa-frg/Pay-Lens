"""Call from a trusted backend after authenticating the live account. Never expose as a signing route."""

from hashlib import sha256
from time import time
from uuid import uuid4
import jwt
from app.services.intents import TOOLS


def issue(key, owner, sid, question, permissions, projection=None, kid="current"):
    if projection and projection.owner != owner:
        raise ValueError("Account mismatch")
    now = int(time())
    payload = dict(
        iss="easypay",
        aud="paylens-chat",
        scope="chat:read",
        iat=now,
        exp=now + 45,
        sub=str(owner),
        sid=str(sid),
        jti=str(uuid4()),
        permissions=sorted(TOOLS.intersection(permissions)),
        snapshot=str(projection.snapshot if projection else uuid4()),
        digest=projection.digest() if projection else "0" * 64,
        question_hash=sha256(question.strip().encode()).hexdigest(),
    )
    return jwt.encode(
        payload, key, algorithm="EdDSA", headers={"kid": kid, "typ": "easypay-chat+jwt"}
    )
