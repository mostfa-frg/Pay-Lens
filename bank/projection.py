"""Only the bank runtime loads per-account reports. No SQL is generated from chat."""

from datetime import date, timedelta
from hashlib import sha256
from time import time
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, StrictInt, ConfigDict
import json

from app.services.assistant import Category, Contract, Name
from app.services.privacy import private

Minor = Annotated[StrictInt, Field(ge=0, le=999999999999999999)]


class Entry(Contract):
    id: UUID
    owner: UUID
    day: date
    merchant: Name
    category: StrictInt
    minor: Minor
    origin: Literal["bank", "sms", "receipt"]
    counted: bool = Field(strict=True)


class Month(Contract):
    period: str
    count: StrictInt
    control: Minor
    amounts: list[Minor] = Field(min_length=1, max_length=100)


class Projection(Contract):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    owner: UUID
    snapshot: UUID
    generated: StrictInt
    currency: Literal["EGP", "USD", "EUR", "SAR", "AED", "GBP", "QAR"]
    complete: bool = Field(strict=True)
    categories: list[Category] = Field(min_length=1, max_length=100)
    months: list[Month] = Field(min_length=2, max_length=2)
    budget: Minor | None
    entries: list[Entry] = Field(max_length=5000)

    def digest(self):
        body = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return sha256(body.encode()).hexdigest()

    def verify(self, ident, today):
        prev = today.replace(day=1) - timedelta(days=1)
        periods = [d.strftime("%Y-%m") for d in (today, prev)]
        if (
            self.owner != ident.owner
            or self.snapshot != ident.snapshot
            or not self.complete
            or self.digest() != ident.digest
            or not 0 <= time() - self.generated <= 300
            or [m.period for m in self.months] != periods
        ):
            raise ValueError("Report unavailable")
        ids = [c.id for c in self.categories]
        if len(set(ids)) != len(ids) or any(
            private(label) for c in self.categories for label in [c.name, *c.aliases]
        ):
            raise ValueError("Invalid labels")
        totals = {p: dict.fromkeys(ids, 0) for p in periods}
        seen = set()
        for item in self.entries:
            period = item.day.strftime("%Y-%m")
            if (
                item.owner != self.owner
                or item.id in seen
                or item.day > today
                or period not in totals
                or item.category not in ids
                or private(item.merchant)
            ):
                raise ValueError("Invalid report")
            seen.add(item.id)
            if item.counted:
                totals[period][item.category] += item.minor
        for m in self.months:
            if (
                m.count != len(ids)
                or m.count != len(m.amounts)
                or sum(m.amounts) != m.control
                or list(totals[m.period].values()) != m.amounts
            ):
                raise ValueError("Incomplete report")
