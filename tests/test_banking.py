import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4, UUID
from unittest.mock import patch
import pytest
import redis
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from app.services.receipt_privacy import redact
from app.services.chat_reports import bank_client
from app.services.knowledge import DOCS, help_reply
from app.services.intents import classify, TOOLS
from bank.sessions import activate, revoke
from bank.issuer import issue
from demo.chat_lab import Lab
from demo.checks import checks

Q = "My spending this month"


@pytest.fixture
def lab(tmp_path):
    lab = Lab(tmp_path)
    with TestClient(lab.api) as c:
        lab.client = c
        yield lab


def send(lab, headers, q=Q):
    return lab.client.post("/v1/chat", headers=headers, json={"question": q})


def test_dashboard():
    results = list(checks())
    assert len(results) == 7 and all(ok for _, ok in results)


@pytest.mark.parametrize(
    "q,expected",
    [
        ("What did I spend this month?", "175.75"),
        ("أنا صرفت كام الشهر ده؟", "175.75"),
        ("How much have I spent on groceries this month?", "125.75"),
        ("وريني مصاريف الشهر ده حسب التصنيف", "50.00"),
        ("ازاي اضيف الإيصال؟", "JPEG"),
        ("ازاي اصور الفاتورة؟", "JPEG"),
        ("How do I upload a receipt?", "JPEG"),
        ("Where did the difference come from?", "50.75"),
        ("My budget", "824.25"),
        ("My receipts", "excluded"),
        ("Check for duplicates", "Metro"),
        ("My subscriptions", "Uber"),
        ("Unusual spending", "no fraud decision"),
        ("Show my transactions at Metro above 100 EGP this month", "125.75"),
        ("آخر مرة دفعت لأوبر كانت امتى؟", "50.00"),
    ],
)
def test_capabilities(lab, q, expected):
    assert expected in lab.ask("Nour", q)["answer"]


def test_all_help_sources():
    for doc in DOCS:
        for q in doc["questions"]:
            assert classify(q).tool == "help", q
            assert help_reply(q).answer == doc["answer"], q
    assert help_reply("my unrelated question") is None
    assert help_reply("How can I attach a receipt?").navigation == "receipts"


def test_replay_race(lab):
    h = lab.headers("Nour", Q)
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: send(lab, h).status_code, range(8)))
    assert sorted(codes) == [200] + [401] * 7


def test_redis_lua(lab):
    if not os.getenv("TEST_REDIS_URL"):
        pytest.skip("Optional disposable Redis server")
    lab.store = redis.Redis.from_url(
        os.environ["TEST_REDIS_URL"], decode_responses=True
    )
    activate(lab.store, lab.accounts["Nour"][0], lab.sessions["Nour"], 90)
    test_replay_race(lab)
    assert "125.00" in lab.ask("Nour", "What about last month?")["answer"]
    revoke(lab.store, lab.accounts["Nour"][0], lab.sessions["Nour"])
    assert send(lab, lab.headers("Nour", Q)).status_code == 401


def test_rotation(lab):
    key = Ed25519PrivateKey.generate()
    lab.cfg.chat_next_public_key = (
        key.public_key()
        .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    uid = lab.accounts["Nour"][0]
    token = issue(
        key, UUID(uid), lab.sessions["Nour"], Q, TOOLS, lab.projections[uid], "next"
    )
    headers = lab.headers("Nour", Q)
    headers["Authorization"] = "Bearer " + token
    assert send(lab, headers).status_code == 200


def test_context_and_logout(lab):
    other = "What about last month?"
    assert "125.75" in lab.ask("Nour", "My spending on food this month")["answer"]
    assert "95.00" in lab.ask("Nour", other)["answer"]
    assert lab.ask("Omar", other)["status"] == "unavailable"
    assert (
        send(lab, lab.headers("Nour", other, permissions=["follow"]), other).json()[
            "status"
        ]
        == "unavailable"
    )
    pending = lab.headers("Nour", Q)
    lab.login("Nour")
    assert send(lab, pending).status_code == 401
    assert lab.ask("Nour", other)["status"] == "unavailable"


@pytest.mark.parametrize("limit", ["chat_session_rpm", "chat_user_rpm"])
def test_quota(lab, limit):
    setattr(lab.cfg, limit, 1)
    assert send(lab, lab.headers("Nour", Q)).status_code == 200
    assert send(lab, lab.headers("Nour", Q)).status_code == 429
    assert send(lab, lab.headers("Omar", Q)).status_code == 200


@pytest.mark.parametrize(
    "mutation",
    ["owner", "count", "control", "complete", "digest", "entry", "amount", "duplicate"],
)
def test_integrity(lab, mutation):
    p = lab.projections[lab.accounts["Nour"][0]]
    h = lab.headers("Nour", Q)
    if mutation == "owner":
        p.owner = uuid4()
    elif mutation == "count":
        p.months[0].count = 1
    elif mutation == "control":
        p.months[0].control += 1
    elif mutation == "complete":
        p.complete = False
    elif mutation == "digest":
        h = lab.headers("Nour", Q, digest="0" * 64)
    elif mutation == "entry":
        p.entries[0].owner = uuid4()
    elif mutation == "amount":
        p.entries[0].minor += 1
    else:
        p.entries.append(p.entries[0])
    if mutation not in ("digest", "owner"):
        h = lab.headers("Nour", Q)
    r = send(lab, h)
    assert r.json()["status"] == "unavailable" and "175.75" not in r.text


def test_redis_outage(lab):
    with patch.object(lab.store, "eval", side_effect=redis.ConnectionError):
        assert send(lab, lab.headers("Nour", Q)).status_code == 503


def test_no_http_gateway(lab):
    lab.cfg.chat_bank_url = "http://localhost"
    with pytest.raises(ValueError):
        bank_client(lab.cfg)


def test_ocr_filter():
    text = "Metro\nTotal 123.00 EGP\nVisa 1234\nOTP 123456\n01111111111\nCVV 555\nعنوان منزلي\n2026-12-01\nuser@example.com"
    assert redact(text) == "Metro\nTotal 123.00 EGP\n2026-12-01"


@pytest.mark.parametrize(
    "q",
    [
        "PIN 1111",
        "CVV 333",
        "رقم البطاقة ١٢٣٤٥٦٧٨٩",
        "كلمة المرور",
        "OTP 123456",
        "user@example.com",
    ],
)
def test_private(q):
    assert classify(q).tool == "deny"


def test_ui_sections():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    ui = AppTest.from_file("../streamlit_chat.py", default_timeout=15).run()
    ui.chat_input[0].set_value(Q).run()
    ui.chat_input[0].set_value("What about last month?").run()
    assert "125.00" in ui.text[-1].value
    for page in (
        "Agent inspector",
        "Retrieval inspector",
        "User simulation",
        "Security tests",
    ):
        ui.selectbox[0].set_value(page).run()
        assert not ui.exception
    ui.button[0].click().run()
    assert len(ui.success) == 7


def test_transactions_by_category(lab):
    result = lab.ask("Nour", "Show my food transactions above 100 EGP this month")
    assert "Metro" in result["answer"] and "Uber" not in result["answer"]


def test_transport_mismatch(lab):
    from app.main import chat_services

    get_store, transport = lab.services()

    def swapped(*args):
        return dict(transport(*args), owner=str(uuid4()))

    lab.api.dependency_overrides[chat_services] = lambda: (get_store, swapped)
    r = send(lab, lab.headers("Nour", Q))
    assert r.status_code == 503 and "175.75" not in r.text


def test_fail_closed_ocr(lab):
    from app.services.receipt_extractor import extract_receipt, ReceiptProviderError
    from demo.cases import CAT

    with (
        patch("app.services.receipt_extractor.local_text", side_effect=OSError),
        patch("google.genai.Client") as client,
    ):
        cfg = lab.cfg.model_copy(
            update=dict(receipt_uploads_approved=True, gemini_api_key="offline")
        )
        with pytest.raises(ReceiptProviderError):
            extract_receipt(b"image", "image/jpeg", CAT, cfg)
        client.assert_not_called()


def test_publisher_review(lab):
    from unittest.mock import Mock
    from bank.publisher import publish, candidates

    p = lab.projections[lab.accounts["Nour"][0]]
    assert len(candidates(p)[0]) == 3
    db = Mock()
    assert publish(db, p.owner, p).digest == p.digest()
    p.entries[-1].counted = True
    p.months[0].amounts[0] += p.entries[-1].minor
    p.months[0].control += p.entries[-1].minor
    with pytest.raises(ValueError, match="duplicate"):
        publish(db, p.owner, p)
    with pytest.raises(ValueError):
        publish(db, uuid4(), p)


def test_database_without_policy_is_denied():
    from unittest.mock import Mock
    from bank.service import verify_policy

    db = Mock()
    db.cursor().execute().fetchone.return_value = None
    with pytest.raises(ValueError):
        verify_policy(db)


def test_output_privacy(lab):
    from app.main import chat_services

    get_store, transport = lab.services()

    def invalid(*args):
        payload = transport(*args)
        payload["reply"]["answer"] = "Card 1111 2222 3333 4444"
        return payload

    lab.api.dependency_overrides[chat_services] = lambda: (get_store, invalid)
    r = send(lab, lab.headers("Nour", Q))
    assert r.status_code == 503 and "1111" not in r.text


def test_ocr_second_layout():
    from app.services.receipt_privacy import local_text

    with patch(
        "app.services.receipt_privacy.read_layout",
        side_effect=["Unreadable", "Total 10.00"],
    ):
        assert local_text(b"image") == "Total 10.00"
