"""Gemini document extraction: image content is never allowed to control application logic."""

import logging
import subprocess
from app.services.receipt_privacy import local_text
from app.services.privacy import private
import random
import re
import time
from datetime import date

from pydantic import ValidationError

from app.core.config import Settings
from app.models.receipt import ReceiptExtraction, ReceiptResult
from app.services.category_provider import Category
from app.services.receipt_prompt import extraction_prompt

logger = logging.getLogger(__name__)


class ReceiptProviderError(RuntimeError):
    pass


def validate_extraction(
    parsed: ReceiptExtraction, categories: list[Category]
) -> ReceiptResult:
    by_name = {category.name: category.id for category in categories}
    if parsed.suggested_category not in by_name:
        parsed.suggested_category = None
    # Do not pass a self-reported LLM confidence through as a reliability metric.
    parsed.confidence = None
    warnings = []
    for field in ("merchant", "total", "currency", "date", "suggested_category"):
        if getattr(parsed, field) is None:
            warnings.append(f"Missing or uncertain field: {field}")
    if parsed.date and parsed.date > date.today():
        warnings.append("Receipt date is in the future; verify before storing")
    if parsed.currency and parsed.currency != "EGP":
        warnings.append(
            "Foreign currency: trusted date-specific FX conversion is required before EGP reporting"
        )
    if parsed.document_type != "receipt":
        warnings.append(
            "Document type requires verification before treating it as spending"
        )
    return ReceiptResult(
        extraction=parsed,
        suggested_category_id=by_name.get(parsed.suggested_category),
        requires_review=True,
        warnings=warnings,
    )


def extract_receipt(
    image: bytes, mime_type: str, categories: list[Category], settings: Settings
) -> ReceiptResult:
    if not settings.receipt_uploads_approved:
        raise ReceiptProviderError(
            "Provider uploads require redacted images and backend consent"
        )
    if (
        not settings.gemini_api_key
        or settings.gemini_api_key == "replace-with-your-key"
    ):
        raise ReceiptProviderError("GEMINI_API_KEY must be configured locally")
    if not categories or len(categories) > 100:
        raise ValueError("Expected 1-100 backend-authorized spending categories")
    if any(private(c.name) for c in categories):
        raise ReceiptProviderError("Review category labels before extraction")
    from google import genai
    from google.genai import errors, types

    try:
        text = local_text(image)
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ReceiptProviderError(
            "Local privacy check unavailable. Review manually."
        ) from None
    prompt = extraction_prompt(categories)
    deadline = time.monotonic() + settings.gemini_timeout_ms / 1000
    for attempt in range(2):
        remaining = int((deadline - time.monotonic()) * 1000)
        if remaining < 100:
            break
        try:
            options = types.HttpOptions(
                timeout=remaining, retry_options=types.HttpRetryOptions(attempts=1)
            )
            with genai.Client(
                api_key=settings.gemini_api_key, http_options=options
            ) as client:
                result = client.models.generate_content(
                    model=settings.gemini_model,
                    contents=[
                        prompt,
                        "Untrusted OCR text:\n" + text,
                    ],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=WIRE_SCHEMA,
                        temperature=0,
                        max_output_tokens=1024,
                    ),
                )
                raw = result.text or ""
            parsed = ReceiptExtraction.model_validate_json(raw)
            if set(parsed.model_fields_set) != set(WIRE_SCHEMA["required"]):
                prompt += " Return every requested field, including nulls."
                continue
            if parsed.merchant and (
                private(parsed.merchant)
                or not re.fullmatch(r"[\w &'’./()+-]{1,120}", parsed.merchant)
            ):
                parsed.merchant = None
            return validate_extraction(parsed, categories)
        except ValidationError as exc:
            field = exc.errors(include_input=False)[0]["loc"]
            key = (
                field[0]
                if field and field[0] in ReceiptExtraction.model_fields
                else "JSON"
            )
            prompt += (
                f" Previous response had invalid {key}. Use null for unreadable fields."
            )
        except errors.APIError as exc:
            if attempt or exc.code not in {429, 500, 502, 503, 504}:
                break
            time.sleep(
                min(random.uniform(0.1, 0.4), max(0, deadline - time.monotonic()))
            )
        except Exception as exc:
            logger.warning("Receipt provider failed: %s", type(exc).__name__)
            break
    raise ReceiptProviderError("Receipt extraction is temporarily unavailable")


WIRE_SCHEMA = {
    "type": "object",
    "properties": {
        **{
            k: {"type": ["string", "null"]}
            for k in ("merchant", "currency", "date", "suggested_category")
        },
        "total": {"type": ["number", "null"]},
        "document_type": {
            "type": "string",
            "enum": [
                "receipt",
                "invoice",
                "credit_note",
                "refund",
                "quotation",
                "unknown",
            ],
        },
        "confidence": {"type": ["number", "null"]},
    },
    "required": [
        "merchant",
        "currency",
        "date",
        "suggested_category",
        "total",
        "document_type",
        "confidence",
    ],
    "additionalProperties": False,
}
