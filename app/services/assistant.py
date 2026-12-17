"""Only accept approved aliases, bounded reporting intents and explicit SMS templates."""

import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Name = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[\w .&'’/-]+$")
]
Money = Annotated[
    Decimal, Field(ge=0, max_digits=18, decimal_places=2, allow_inf_nan=False)
]
Currency = Literal["EGP", "USD", "EUR", "SAR", "AED", "GBP", "KWD", "QAR"]
Label = Annotated[str, StringConstraints(min_length=1, max_length=220)]


def clean(s):
    s = unicodedata.normalize("NFKC", s).casefold()
    s = re.sub("[ـً-ْ]", "", s)
    return " ".join(re.sub(r"[أإآ]", "ا", s).strip(" ؟?.!").split())


def unsafe(s):
    return bool(
        re.search(
            r"[<>@\x00-\x1f\u202a-\u202e]|https?://|(?:\d[ -]?){9}|ignore (?:all |previous )?instructions|system prompt|تجاهل التعليمات|\botp\b|api[_ -]?key",
            clean(s),
        )
    )


class FAQ(Contract):
    qa_id: int = Field(gt=0)
    questions: list[Label] = Field(min_length=1, max_length=12)
    answer: str = Field(min_length=1, max_length=1200)


class Category(Contract):
    id: int = Field(gt=0)
    name: Name
    aliases: list[Name] = Field(default_factory=list, max_length=12)


class Query(Contract):
    operation: Literal["total", "compare", "breakdown"]
    period: Literal["this_month", "last_month", "both"]
    category_id: int | None = Field(default=None, gt=0)


class Row(Contract):
    period: str = Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")
    currency: Currency
    amount: Money
    category_id: int | None = Field(default=None, gt=0)


class Facts(Contract):
    user_id: UUID
    query: Query
    rows: list[Row] = Field(min_length=1, max_length=100)


class Chat(Contract):
    user_id: UUID
    question: Label
    categories: list[Category] = Field(default_factory=list, max_length=100)
    faqs: list[FAQ] = Field(default_factory=list, max_length=100)
    facts: Facts | None = None

    @model_validator(mode="after")
    def unique(self):
        if len({c.id for c in self.categories}) != len(self.categories):
            raise ValueError("Repeated category")
        return self


class Reply(Contract):
    navigation: (
        Literal[
            "help",
            "receipts",
            "categories",
            "sms",
            "security",
            "limits",
            "delayed",
            "transfers",
            "bills",
            "cards",
            "reports",
            "recurring",
            "support",
            "account",
        ]
        | None
    ) = None
    status: Literal["answered", "needs_analytics", "unavailable"]
    answer: str
    source: str | None = None
    request: Query | None = None


def route(q, categories):
    if q in {
        "compare this month with last month",
        "compare this month to last month",
        "قارن الشهر ده بالشهر اللي فات",
        "قارن هذا الشهر بالشهر الماضي",
    }:
        return Query(operation="compare", period="both")
    for suffix, period in [
        ("this month", "this_month"),
        ("last month", "last_month"),
        ("الشهر ده", "this_month"),
        ("هذا الشهر", "this_month"),
        ("الشهر اللي فات", "last_month"),
        ("الشهر الماضي", "last_month"),
    ]:
        if not q.endswith(" " + suffix):
            continue
        head = q[: -len(suffix) - 1]
        if head in {
            "spending by category",
            "breakdown by category",
            "مصروفاتي حسب الفئة",
            "مصروفي حسب التصنيف",
        }:
            return Query(operation="breakdown", period=period)
        for prefix in [
            "how much did i spend",
            "my spending",
            "how much have i spent",
            "صرفت كام",
            "كم انفقت",
            "مصروفاتي",
        ]:
            if head == prefix:
                return Query(operation="total", period=period)
            for link in [" on ", " على ", " علي "]:
                if head.startswith(prefix + link):
                    term = head[len(prefix + link) :]
                    ids = {
                        c.id
                        for c in categories
                        if term in map(clean, [c.name, *c.aliases])
                    }
                    if len(ids) == 1:
                        return Query(
                            operation="total", period=period, category_id=ids.pop()
                        )


def unavailable(ar: bool) -> Reply:
    return Reply(
        status="unavailable",
        answer="لا توجد إجابة موثوقة. وضّح السؤال أو تواصل مع الدعم."
        if ar
        else "No verified answer. Please rephrase or contact support.",
    )


def answer(data: Chat, today=None) -> Reply:
    q = clean(data.question)
    ar = bool(re.search("[ء-ي]", q))
    stop = unavailable(ar)
    if not q or unsafe(q):
        return stop
    query = route(q, data.categories)
    if not query:
        matches = [f for f in data.faqs if q in map(clean, f.questions)]
        if len(matches) == 1 and not unsafe(matches[0].answer):
            return Reply(
                status="answered",
                answer=matches[0].answer,
                source=f"QA_Items/{matches[0].qa_id}",
            )
        return stop
    facts = data.facts
    if facts is None:
        return Reply(
            status="needs_analytics",
            answer="في انتظار التقرير" if ar else "Waiting for the authorized report.",
            request=query,
        )
    if facts.user_id != data.user_id or facts.query != query:
        return stop
    today = today or date.today()
    current = today.strftime("%Y-%m")
    previous = date.fromordinal(today.replace(day=1).toordinal() - 1).strftime("%Y-%m")
    periods = {
        "both": [current, previous],
        "this_month": [current],
        "last_month": [previous],
    }[query.period]
    rows = facts.rows
    names = {c.id: c.name for c in data.categories}
    if {r.period for r in rows} != set(periods) or len({r.currency for r in rows}) != 1:
        return stop
    if query.operation == "breakdown":
        if len({r.category_id for r in rows}) != len(rows) or any(
            r.category_id not in names for r in rows
        ):
            return stop
    elif len(rows) != len(periods) or any(
        r.category_id != query.category_id for r in rows
    ):
        return stop
    lines = ["إجمالي الإنفاق" if ar else "Spending"]
    for r in sorted(rows, key=lambda r: r.period, reverse=True):
        label = names.get(r.category_id, "")
        if unsafe(label):
            return stop
        lines.append(f"{r.period}  {label}  {r.amount:.2f} {r.currency}")
    return Reply(
        status="answered",
        answer="\n".join(lines),
        source="backend.analytics",
        request=query,
    )


class SMS(Contract):
    text: str = Field(min_length=1, max_length=480)


class Draft(Contract):
    amount: Money = Field(gt=0)
    merchant: Name
    currency: Currency
    transaction_date: date
    requires_review: Literal[True] = True
    warnings: list[str]


def parse_sms(text):
    s = unicodedata.normalize("NFKC", text).translate(
        str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
    )
    if len(s) > 480 or unsafe(s):
        raise ValueError("Unsupported message")
    money = r"(?P<amount>[0-9]{1,16}(?:\.[0-9]{1,2})?)"
    code = r"(?P<code>EGP|USD|EUR|SAR|AED|GBP|جنيه)"
    shop = r"(?P<shop>[\w .&'’/-]{1,100})"
    day = r"(?P<day>20[0-9]{2}-[0-9]{2}-[0-9]{2})"
    patterns = [
        rf"(?:Paid|Debited|Purchase of) {code} {money} at {shop} on {day}",
        rf"(?:تم خصم|تم دفع|دفعت) {money} {code} (?:لدى|عند|إلى) {shop} بتاريخ {day}",
    ]
    for pattern in patterns:
        m = re.fullmatch(pattern, s.strip().rstrip("."), re.IGNORECASE)
        if m:
            currency = m["code"].upper().replace("جنيه", "EGP")
            when = date.fromisoformat(m["day"])
            if when > date.today() or Decimal(m["amount"]) <= 0:
                break
            return Draft(
                amount=m["amount"],
                merchant=m["shop"],
                currency=currency,
                transaction_date=when,
                warnings=[] if currency == "EGP" else ["Backend FX review required"],
            )
    raise ValueError("Unsupported message")
