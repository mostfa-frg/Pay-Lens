import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import Settings, app, get_settings, recent
from app.models.receipt import ReceiptExtraction
from app.services.assistant import Chat, answer
from app.services.category_provider import Category
from app.services.receipt_extractor import (
    ReceiptProviderError,
    extract_receipt,
    validate_extraction,
)

user = "00000000-0000-4000-8000-000000000001"
catalog = [Category(id=3, name="Food")]
cfg = Settings(
    _env_file=None,
    service_api_key="unit-test",
    gemini_api_key="unit-test",
    receipt_uploads_approved=True,
)


@pytest.fixture
def client():
    recent.clear()
    app.dependency_overrides[get_settings] = lambda: cfg
    with TestClient(app, headers={"X-Service-Token": cfg.service_api_key}) as c:
        yield c
    app.dependency_overrides.clear()
    recent.clear()


def test_http(client):
    assert client.get("/health", headers={"X-Service-Token": "bad"}).status_code == 401
    assert client.get("/ready").status_code == 200
    assert client.post("/v1/messages/parse", json={"text": "hi"}).status_code == 403
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(
        update={"sms_enabled": True}
    )
    data = client.post(
        "/v1/messages/parse", json={"text": "Paid USD 25 at Metro on 2026-01-01"}
    ).json()
    assert data["requires_review"] and data["warnings"]
    assert client.post("/v1/chat", content=b"x" * 262145).status_code == 413
    bad = client.post("/v1/chat", json={"question": "sensitive"})
    assert bad.status_code == 401 and "sensitive" not in bad.text
    assert (
        client.post(
            "/v1/chat", json={"user_id": user, "question": "my spending last month"}
        ).status_code
        == 422
    )
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(
        update={"requests_per_minute": 1}
    )
    assert client.get("/health").status_code == 429


def test_faq():
    q = "كيف أضيف بطاقة؟"
    faq = dict(qa_id=8, questions=[q], answer="افتح إدارة الحساب.")
    data = Chat(user_id=user, question=q, faqs=[faq])
    assert answer(data).source == "QA_Items/8"
    data.faqs[0].answer = "<script>"
    assert answer(data).status == "unavailable"


def test_periods():
    data = Chat(user_id=user, question="Compare this month with last month")
    query = answer(data).request
    rows = [
        dict(period=p, amount="500.00", currency="EGP") for p in ["2025-12", "2026-01"]
    ]
    complete = Chat(
        **{**data.model_dump(), "facts": dict(user_id=user, query=query, rows=rows)}
    )
    assert answer(complete, date(2026, 1, 2)).status == "answered"
    assert answer(complete, date(2026, 2, 2)).status == "unavailable"
    complete.facts.rows[0].currency = "USD"
    assert answer(complete, date(2026, 1, 2)).status == "unavailable"


@pytest.mark.parametrize("doc", ["refund", "credit_note", "quotation", "unknown"])
def test_document(doc):
    result = validate_extraction(
        ReceiptExtraction(document_type=doc, date="2099-05-01"), catalog
    )
    assert result.requires_review and any("future" in w for w in result.warnings)
    assert any("Document type" in w for w in result.warnings)


def test_provider_retry(monkeypatch):
    monkeypatch.setattr(
        "app.services.receipt_extractor.local_text", lambda _: "Total 55"
    )
    good = dict(
        merchant="نور",
        total=55,
        currency="EGP",
        suggested_category="Food",
        document_type="receipt",
        date="2026-01-01",
        confidence=None,
    )
    with patch("google.genai.Client") as client:
        call = client.return_value.__enter__.return_value.models.generate_content
        call.side_effect = [
            SimpleNamespace(text="bad"),
            SimpleNamespace(text=json.dumps(good)),
        ]
        assert (
            extract_receipt(b"bytes", "image/jpeg", catalog, cfg).suggested_category_id
            == 3
        )
        assert call.call_count == 2
        call.side_effect = TimeoutError()
        with pytest.raises(ReceiptProviderError):
            extract_receipt(b"bytes", "image/jpeg", catalog, cfg)
        assert call.call_count == 3


def test_privacy_gate():
    with pytest.raises(ReceiptProviderError):
        extract_receipt(
            b"bytes",
            "image/jpeg",
            catalog,
            cfg.model_copy(update={"receipt_uploads_approved": False}),
        )
