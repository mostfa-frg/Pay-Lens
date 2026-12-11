"""Unit and API-contract tests without sending data to Gemini."""

from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings, get_settings
from app.main import app
from app.models.receipt import ReceiptExtraction, ReceiptResult
from app.services.category_provider import (
    BackendProvidedCategoryProvider,
    CategoryCatalogError,
)
from app.services.receipt_extractor import extraction_prompt, validate_extraction
from app.utils.images import normalize_receipt_image


def make_settings():
    return Settings(_env_file=None, service_api_key="test-service-secret")


CATALOG = '[{"id":4,"name":"Groceries"},{"id":20,"name":"University"}]'


def test_dynamic_category_parsing_and_ids():
    values = BackendProvidedCategoryProvider().resolve(CATALOG)
    assert values[1].id == 20
    assert "University" in extraction_prompt(values)


def test_dynamic_category_validation():
    for payload in (
        "grocieres",
        "[]",
        '[{"id":1,"name":"A"},{"id":1,"name":"B"}]',
        '[{"id":1,"name":"A"},{"id":2,"name":"a"}]',
    ):
        try:
            BackendProvidedCategoryProvider().resolve(payload)
        except CategoryCatalogError:
            pass
        else:
            raise AssertionError(f"Invalid categories allowed: {payload}")


def test_extraction_flags_foreign_currency_and_untrusted_category():
    values = BackendProvidedCategoryProvider().resolve(CATALOG)
    parsed = ReceiptExtraction(
        merchant="Store",
        total="100",
        currency="USD",
        date="2021-09-17",
        suggested_category="Invented",
        confidence=1,
    )
    result = validate_extraction(parsed, values)
    assert result.extraction.suggested_category is None
    assert result.suggested_category_id is None
    assert result.extraction.confidence is None
    assert any("Foreign currency" in item for item in result.warnings)


def test_normalization():
    buf = BytesIO()
    Image.new("RGB", (30, 30), "white").save(buf, "PNG")
    normalized, mime = normalize_receipt_image(buf.getvalue(), 100_000)
    assert mime == "image/jpeg"
    assert normalized.startswith(b"\xff\xd8")


def test_missing_auth():
    app.dependency_overrides[get_settings] = make_settings
    try:
        response = TestClient(app).post("/v1/receipts/extract")
        assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_invalid_upload():
    app.dependency_overrides[get_settings] = make_settings
    try:
        response = TestClient(app).post(
            "/v1/receipts/extract",
            headers={"X-Service-Token": "test-service-secret"},
            files={"image": ("receipt.png", b"invalid", "image/png")},
            data={"categories": CATALOG},
        )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_dynamic_categories_http(monkeypatch):
    observed = {}

    def fake_extract(image, mime, categories, settings):
        observed["categories"] = categories
        return ReceiptResult(
            extraction=ReceiptExtraction(
                merchant="METRO",
                total="373.99",
                currency="EGP",
                date="2021-09-17",
                suggested_category="University",
                confidence=None,
            ),
            suggested_category_id=20,
        )

    monkeypatch.setattr("app.api.receipts.extract_receipt", fake_extract)
    buf = BytesIO()
    Image.new("RGB", (30, 30), "white").save(buf, "JPEG")
    app.dependency_overrides[get_settings] = make_settings
    try:
        response = TestClient(app).post(
            "/v1/receipts/extract",
            headers={"X-Service-Token": "test-service-secret"},
            files={"image": ("receipt.jpg", buf.getvalue(), "image/jpeg")},
            data={"categories": CATALOG},
        )
        assert response.status_code == 200, response.text
        assert observed["categories"][1].name == "University"
        assert response.json()["suggested_category_id"] == 20
    finally:
        app.dependency_overrides.clear()
