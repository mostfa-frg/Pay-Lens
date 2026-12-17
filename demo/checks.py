"""Isolated, deterministic checks. No database paths, tokens or IDs shown in UI."""

from contextlib import closing
from tempfile import TemporaryDirectory
import sqlite3
from fastapi.testclient import TestClient
from demo.chat_lab import Lab
from bank.sessions import revoke


def checks():
    q = "My spending this month"
    with TemporaryDirectory() as root:
        lab = Lab(root)
        with TestClient(lab.api) as client:

            def send(headers, **fields):
                return client.post(
                    "/v1/chat", headers=headers, json={"question": q, **fields}
                )

            h = lab.headers("Nour", q)
            first = send(h)
            yield (
                "Expected total",
                "175.75" in first.text and "900.00" not in first.text,
            )
            yield "Single use", send(h).status_code == 401
            yield (
                "Reject owner field",
                send(
                    lab.headers("Nour", q), user_id=lab.accounts["Omar"][0]
                ).status_code
                == 422,
            )
            yield (
                "Scoped tools",
                send(lab.headers("Nour", q, permissions=[])).json()["status"]
                == "unavailable",
            )
            yield (
                "Swapped snapshot",
                send(lab.headers("Nour", q, snapshot=lab.accounts["Omar"][1])).json()[
                    "status"
                ]
                == "unavailable",
            )
            owner = lab.accounts["Nour"][0]
            with closing(sqlite3.connect(lab.root / f"{owner}.sqlite")) as db:
                db.execute("DELETE FROM spending WHERE category_id=2")
                db.commit()
            yield (
                "Missing category",
                send(lab.headers("Nour", q)).json()["status"] == "unavailable",
            )
            h = lab.headers("Omar", q)
            revoke(lab.store, lab.accounts["Omar"][0], lab.sessions["Omar"])
            yield "Logout invalidates pending request", send(h).status_code == 401
