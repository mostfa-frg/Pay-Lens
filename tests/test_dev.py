from fastapi.testclient import TestClient

from app.main import app as service, get_settings, Settings
from dev import app


def test_local_docs_keep_service_auth(monkeypatch):
    cfg = Settings(_env_file=None, service_api_key="only-for-tests")
    monkeypatch.setitem(service.dependency_overrides, get_settings, lambda: cfg)
    headers = {"X-Service-Token": cfg.service_api_key}
    with TestClient(app) as client:
        docs = client.get("/docs")
        assert docs.status_code == 200 and "SwaggerUIBundle" in docs.text
        spec = client.get("/openapi.json").json()
        assert set(spec["paths"]) == {
            "/health",
            "/ready",
            "/ready/chat",
            "/v1/receipts/extract",
            "/v1/chat",
            "/v1/messages/parse",
        }
        assert spec["security"] == [{"ServiceToken": []}]
        scheme = spec["components"]["securitySchemes"]["ServiceToken"]
        assert scheme == {"name": "X-Service-Token", "in": "header", "type": "apiKey"}
        route = spec["paths"]["/v1/receipts/extract"]["post"]
        assert "multipart/form-data" in route["requestBody"]["content"]
        assert not route.get("parameters")
        assert client.get("/health").status_code == 401
        assert client.get("/health", headers=headers).json() == {"status": "ok"}
    with TestClient(service, headers=headers) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
