"""Synthetic EasyPay backend for local testing only. Never import from app/."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import Settings, get_settings, chat, invalid, RequestValidationError


class Lab:
    def __init__(self, root):
        self.root = Path(root)
        self.key = Ed25519PrivateKey.generate()
        self.cfg = Settings(
            _env_file=None,
            service_api_key=uuid4().hex,
            chat_reports_dir=str(root),
            chat_public_key=self.key.public_key()
            .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            .decode(),
        )
        self.accounts = {}
        for name, amounts in [
            ("Nour", (12575, 5000, 9500, 3000)),
            ("Omar", (78000, 12000, 60000, 9000)),
        ]:
            uid, version = str(uuid4()), str(uuid4())
            self.accounts[name] = (uid, version)
            day = datetime.now(ZoneInfo("Africa/Cairo")).date()
            months = [
                day.strftime("%Y-%m"),
                (day.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"),
            ]
            with closing(sqlite3.connect(self.root / f"{uid}.sqlite")) as db:
                db.executescript(
                    (
                        Path(__file__).parents[1] / "app/services/chat_reports.sql"
                    ).read_text()
                )
                db.execute(
                    "INSERT INTO report VALUES(1,?,?,?,?)",
                    (uid, version, int(time.time()), "EGP"),
                )
                for n, month in enumerate(months):
                    for j, (label, alias) in enumerate(
                        [("Food", "الأكل"), ("Transport", "المواصلات")]
                    ):
                        db.execute(
                            "INSERT INTO spending VALUES(?,?,?,?,?,?)",
                            (
                                uid,
                                month,
                                j + 1,
                                label,
                                json.dumps([alias]),
                                amounts[2 * n + j],
                            ),
                        )
                db.commit()

    def headers(self, name, q, **override):
        uid, snap = self.accounts[name]
        now = int(time.time())
        claims = dict(
            iss="easypay",
            aud="paylens-chat",
            sub=uid,
            iat=now,
            exp=now + 45,
            scope="chat:read",
            snapshot=snap,
            question_hash=sha256(q.strip().encode()).hexdigest(),
        )
        claims.update(override)
        token = jwt.encode(claims, self.key, algorithm="EdDSA")
        return {
            "Authorization": f"Bearer {token}",
            "X-Service-Token": self.cfg.service_api_key,
        }


def ask(name, q):
    with TemporaryDirectory() as root:
        lab = Lab(root)
        api = FastAPI()
        api.dependency_overrides[get_settings] = lambda: lab.cfg
        api.add_exception_handler(RequestValidationError, invalid)
        api.post("/v1/chat")(chat)
        with TestClient(api) as client:
            response = client.post(
                "/v1/chat", json={"question": q}, headers=lab.headers(name, q)
            )
            response.raise_for_status()
            return response.json()
