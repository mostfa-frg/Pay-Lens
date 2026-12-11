"""Trusted per-request category catalogue, supplied by the authenticated application backend.

No user catalogue is stored here. Category management and ownership belong to EasyPay.
The service token is required *before* this provider sees request data.
"""

import json
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class CategoryCatalogError(ValueError):
    """Invalid category catalogue contract from the calling backend."""


class Category(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        name = " ".join(value.split())
        if not name:
            raise ValueError("Category cannot be blank")
        return name


class CategoryProvider(Protocol):
    def resolve(self, catalog_json: str) -> list[Category]: ...


class BackendProvidedCategoryProvider:
    """Read only a trusted backend-supplied catalogue, not an end-user preference payload."""

    def resolve(self, catalog_json: str) -> list[Category]:
        if len(catalog_json) > 20_000:
            raise CategoryCatalogError("Category catalogue exceeds size limit")
        try:
            raw = json.loads(catalog_json)
            if not isinstance(raw, list) or not (1 <= len(raw) <= 100):
                raise CategoryCatalogError(
                    "categories must be a JSON array of 1-100 items"
                )
            categories = [Category.model_validate(entry) for entry in raw]
        except (
            RecursionError,
            ValueError,
            json.JSONDecodeError,
            ValidationError,
            TypeError,
        ) as exc:
            raise CategoryCatalogError(
                "Invalid category catalogue: expected id and name"
            ) from exc
        ids = [entry.id for entry in categories]
        names = [entry.name.casefold() for entry in categories]
        if len(ids) != len(set(ids)) or len(names) != len(set(names)):
            raise CategoryCatalogError("Category IDs and names must be unique")
        return categories


class InMemoryCategoryProvider:
    """Test double for the backend category catalogue; not persistence."""

    def __init__(self, categories: list[Category]):
        self.categories = categories

    def resolve(self, catalog_json: str) -> list[Category]:
        return self.categories
