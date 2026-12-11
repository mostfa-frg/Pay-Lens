"""AI output contract: no persistence, accounting or application authentication."""

from datetime import date as Date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentType = Literal[
    "receipt", "invoice", "credit_note", "refund", "quotation", "unknown"
]


class ReceiptExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant: str | None = Field(
        default=None, description="Merchant printed on receipt; null if unreadable"
    )
    total: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=18,
        decimal_places=2,
        description="Grand total, not subtotal",
    )
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    date: Date | None = None
    suggested_category: str | None = None
    document_type: DocumentType = "unknown"
    confidence: float | None = Field(default=None, ge=0, le=1)


class ReceiptResult(BaseModel):
    extraction: ReceiptExtraction
    suggested_category_id: int | None = None
    requires_review: Literal[True] = True
    warnings: list[str] = Field(default_factory=list)
