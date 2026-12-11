"""Authenticated backend-to-AI API. No category storage, accounts, or reports."""

import hmac
import logging

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.models.receipt import ReceiptResult
from app.services.category_provider import (
    BackendProvidedCategoryProvider,
    CategoryCatalogError,
    CategoryProvider,
)
from app.services.receipt_extractor import ReceiptProviderError, extract_receipt
from app.utils.images import InvalidReceiptImage, normalize_receipt_image

router = APIRouter(prefix="/v1/receipts", tags=["receipts"])
logger = logging.getLogger(__name__)


def require_service_auth(
    x_service_token: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> Settings:
    if (
        not settings.service_api_key
        or settings.service_api_key == "replace-with-a-random-secret"
    ):
        raise HTTPException(
            status_code=503, detail="Service authentication is not configured"
        )
    if not x_service_token or not hmac.compare_digest(
        x_service_token.encode(), settings.service_api_key.encode()
    ):
        raise HTTPException(status_code=401, detail="Invalid service credentials")
    return settings


def get_category_provider() -> CategoryProvider:
    return BackendProvidedCategoryProvider()


@router.post("/extract", response_model=ReceiptResult)
async def extract(
    image: UploadFile = File(...),
    categories: str = Form(
        ..., description='Backend-authorized JSON array: [{"id":1,"name":"Groceries"}]'
    ),
    settings: Settings = Depends(require_service_auth),
    category_provider: CategoryProvider = Depends(get_category_provider),
) -> ReceiptResult:
    """Only a trusted authenticated backend may supply the user's allowed category IDs."""
    try:
        try:
            catalog = category_provider.resolve(categories)
        except CategoryCatalogError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raw = await image.read(settings.max_upload_bytes + 1)
        normalized, mime = await run_in_threadpool(
            normalize_receipt_image, raw, settings.max_upload_bytes
        )
        return await run_in_threadpool(
            extract_receipt, normalized, mime, catalog, settings
        )
    except InvalidReceiptImage as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ReceiptProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        await image.close()
