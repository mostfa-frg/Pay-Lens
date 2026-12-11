"""Synthetic fixtures. Expected labels are independent of live model responses."""

import json
from pathlib import Path
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app.main import app, get_settings, Settings
from app.services.category_provider import Category

USER = "00000000-0000-4000-8000-000000000001"
CAT = [Category(id=7, name="Groceries"), Category(id=18, name="مطاعم")]
CASES = [
    ("en", "Metro", 115, "EGP", "2025-05-01", "Groceries"),
    ("ar", "مطعم نور", 90, "EGP", "2025-05-02", "مطاعم"),
    ("mixed", "Market", 24, "USD", "2025-05-03", "Groceries"),
    ("rotated", "Metro", 115, "EGP", "2025-05-01", "Groceries"),
    ("blank", None, None, None, None, None),
]
FIELDS = ["merchant", "total", "currency", "date", "suggested_category"]


def expected(i):
    return dict(zip(FIELDS, CASES[i][1:], strict=True))


def image(i):
    return (Path(__file__).parent / (CASES[i][0] + ".png")).read_bytes()


def score(actual, truth):
    return {key: actual.get(key) == truth[key] for key in FIELDS}


@contextmanager
def api(sms=False):
    import secrets

    settings = Settings(
        _env_file=None,
        service_api_key=secrets.token_hex(24),
        gemini_api_key="offline",
        sms_enabled=sms,
        receipt_uploads_approved=True,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(
            app, headers={"X-Service-Token": settings.service_api_key}
        ) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_settings, None)


def upload(client):
    return client.post(
        "/v1/receipts/extract",
        files={"image": ("sample.png", image(0), "image/png")},
        data={"categories": json.dumps([c.model_dump() for c in CAT])},
    )
