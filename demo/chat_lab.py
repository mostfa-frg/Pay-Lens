"""Synthetic issuer and bank adapter. No demo signing authority in the AI image."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4, UUID
from zoneinfo import ZoneInfo
import json
import sqlite3
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fakeredis import FakeRedis
import jwt

from app.main import (
    Settings,
    get_settings,
    chat,
    chat_services,
    invalid,
    RequestValidationError,
)
from app.services.intents import TOOLS
from bank.issuer import issue
from bank.sessions import activate, revoke
from bank.service import execute
from bank.projection import Projection, Entry, Month
from app.services.assistant import Category


class Lab:
    def __init__(self, root):
        self.root = Path(root)
        self.key = Ed25519PrivateKey.generate()
        self.store = FakeRedis(decode_responses=True)
        self.cfg = Settings(
            _env_file=None,
            service_api_key=uuid4().hex,
            chat_public_key=self.key.public_key()
            .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            .decode(),
        )
        self.accounts = {}
        self.sessions = {}
        self.projections = {}
        self.api = FastAPI()
        self.api.dependency_overrides[get_settings] = lambda: self.cfg
        self.api.dependency_overrides[chat_services] = self.services
        self.api.add_exception_handler(RequestValidationError, invalid)
        self.api.post("/v1/chat")(chat)
        for name, amounts in [
            ("Nour", (12575, 5000, 9500, 3000)),
            ("Omar", (78000, 12000, 60000, 9000)),
        ]:
            uid, version = str(uuid4()), str(uuid4())
            self.accounts[name] = (uid, version)
            self.login(name)
            day = datetime.now(ZoneInfo("Africa/Cairo")).date()
            dates = [
                day.replace(day=1),
                (day.replace(day=1) - timedelta(days=1)).replace(day=1),
            ]
            cats = [
                Category(id=1, name="Food", aliases=["الأكل", "groceries", "اكل"]),
                Category(id=2, name="Transport", aliases=["المواصلات", "مواصلات"]),
            ]
            entries = []
            months = []
            now = int(time.time())
            with closing(sqlite3.connect(self.root / f"{uid}.sqlite")) as db:
                db.executescript(
                    Path(__file__).with_name("chat_reports.sql").read_text()
                )
                db.execute(
                    "INSERT INTO report VALUES(1,?,?,?,?)", (uid, version, now, "EGP")
                )
                for n, d in enumerate(dates):
                    month = d.strftime("%Y-%m")
                    values = list(amounts[n * 2 : n * 2 + 2])
                    months.append(
                        Month(
                            period=month, count=2, control=sum(values), amounts=values
                        )
                    )
                    for c, v, m in zip(cats, values, ["Metro", "Uber"]):
                        db.execute(
                            "INSERT INTO spending VALUES(?,?,?,?,?,?)",
                            (uid, month, c.id, c.name, json.dumps(c.aliases), v),
                        )
                        entries.append(
                            Entry(
                                id=uuid4(),
                                owner=uid,
                                day=d,
                                merchant=m,
                                category=c.id,
                                minor=v,
                                origin="bank",
                                counted=True,
                            )
                        )
                db.commit()
            for source in ("receipt", "sms"):
                entries.append(
                    entries[0].model_copy(
                        update=dict(id=uuid4(), origin=source, counted=False)
                    )
                )
            self.projections[uid] = Projection(
                owner=uid,
                snapshot=version,
                generated=now,
                currency="EGP",
                complete=True,
                categories=cats,
                months=months,
                budget=100000,
                entries=entries,
            )

    def login(self, name):
        uid = self.accounts[name][0]
        if name in self.sessions:
            revoke(self.store, uid, self.sessions[name])
        sid = uuid4()
        activate(self.store, uid, sid, 900)
        self.sessions[name] = sid

    def load(self, ident):
        uid = str(ident.owner)
        p = self.projections[uid].model_copy(deep=True)
        with closing(
            sqlite3.connect(
                (self.root / f"{uid}.sqlite").resolve().as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            db.execute("BEGIN")
            p.generated, p.currency = db.execute(
                "SELECT generated_at,currency FROM report WHERE owner=? AND snapshot=?",
                (uid, str(ident.snapshot)),
            ).fetchone()
            for month in p.months:
                rows = db.execute(
                    "SELECT category_id,category_name,aliases,minor FROM spending WHERE owner=? AND period=? ORDER BY category_id",
                    (uid, month.period),
                ).fetchall()
                if [
                    Category(id=k, name=n, aliases=json.loads(a)) for k, n, a, v in rows
                ] != p.categories:
                    raise ValueError
                month.amounts = [r[-1] for r in rows]
        return p

    def services(self):
        return lambda: self.store, lambda request, data, cfg: execute(
            request, data, cfg, self.store, self.load
        )

    def headers(self, name, q, **changes):
        uid, _ = self.accounts[name]
        token = issue(
            self.key, UUID(uid), self.sessions[name], q, TOOLS, self.projections[uid]
        )
        if changes:
            claims = jwt.decode(token, options={"verify_signature": False})
            claims.update(changes)
            token = jwt.encode(
                claims,
                self.key,
                algorithm="EdDSA",
                headers={"kid": "current", "typ": "easypay-chat+jwt"},
            )
        return {
            "Authorization": "Bearer " + token,
            "X-Service-Token": self.cfg.service_api_key,
        }

    def ask(self, name, q):
        with TestClient(self.api) as client:
            r = client.post(
                "/v1/chat", json={"question": q}, headers=self.headers(name, q)
            )
            r.raise_for_status()
            return r.json()


def ask(name, q):
    with TemporaryDirectory() as root:
        return Lab(root).ask(name, q)
