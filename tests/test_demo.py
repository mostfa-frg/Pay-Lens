import json
import httpx
from demo.cases import api, upload, score, expected


def test_sdk_wire(monkeypatch):
    # Intercept the SDK at HTTP level, including its JSON and image serialization.
    import os

    for key in list(os.environ):
        if key.lower().endswith("_proxy"):
            monkeypatch.delenv(key)
    monkeypatch.setattr(
        "app.services.receipt_extractor.local_text", lambda _: "Total 146500"
    )
    original = httpx.Client.send

    def send(self, request, **kwargs):
        if request.url.host == "testserver":
            return original(self, request, **kwargs)
        data = json.loads(request.content)
        assert data["generationConfig"]["responseMimeType"] == "application/json"
        assert "inlineData" not in str(data) and "Total 146500" in str(data)
        raw = dict(**expected(0), document_type="receipt", confidence=None)
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": json.dumps(raw)}],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    # Call the original ASGI transport for the private API, intercept only Gemini.
    with api() as client:
        result = upload(client)
        assert result.status_code == 200
        output = result.json()
        assert output["requires_review"] and output["suggested_category_id"] == 7
        assert all(
            score(
                dict(output["extraction"], total=float(output["extraction"]["total"])),
                expected(0),
            ).values()
        )


def test_uploaded_receipts():
    from app.utils.images import normalize_receipt_image
    from demo.cases import CASES, image

    assert len(CASES) == 3
    for index, total in enumerate([146500, 13685, 9150]):
        raw = image(index)
        assert raw.startswith(b"\x89PNG")
        jpeg, mime = normalize_receipt_image(raw, 5 * 1024 * 1024)
        assert mime == "image/jpeg" and jpeg.startswith(b"\xff\xd8")
        assert expected(index)["total"] == total
        assert expected(index)["currency"] is None
        assert not score({}, expected(index))["currency"]
