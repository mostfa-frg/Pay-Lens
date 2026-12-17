"""Local EN/AR intent grammar. Only named capabilities can reach the bank."""

from dataclasses import dataclass
import re
from app.services.assistant import clean, route
from app.services.privacy import private


@dataclass(frozen=True)
class Plan:
    tool: str
    text: str
    term: str = ""
    minimum: int = 0
    category: str = ""


EXAMPLES = {
    "insights": [
        "why did my spending increase",
        "where did the difference come from",
        "explain my spending",
        "ليه مصاريفي زادت الشهر ده",
        "الفرق جه منين",
    ],
    "budget": ["my budget", "my budget progress", "ميزانيتي", "فاضل كام من الميزانية"],
    "receipts": ["my receipts", "show my receipts", "ايصالاتي", "وريني ايصالاتي"],
    "duplicates": [
        "check for duplicates",
        "duplicate expenses",
        "راجع المصاريف المكررة",
    ],
    "recurring": [
        "my subscriptions",
        "recurring expenses",
        "اشتراكاتي",
        "مصاريفي المتكررة",
    ],
    "alerts": [
        "unusual spending",
        "spending alerts",
        "في مصاريف غريبة",
        "تنبيهات المصاريف",
    ],
    "follow": [
        "what about last month",
        "and last month",
        "طب الشهر اللي فات",
        "والشهر اللي فات",
        "what about this month",
        "والشهر ده",
    ],
}
TOOLS = frozenset({"total", "compare", "breakdown", "transactions", *EXAMPLES.keys()})


def classify(raw):
    q = clean(raw)
    if not q or private(raw):
        return Plan("deny", "")
    for tag, examples in EXAMPLES.items():
        if q in map(clean, examples):
            return Plan(tag, q)
    q = re.sub(r"^(?:please |انا |ممكن |لو سمحت )", "", q)
    q = re.sub(r"^what did i spend\b", "how much did i spend", q)
    q = re.sub(
        r"^وريني مصاريف (الشهر ده|الشهر اللي فات) حسب التصنيف$",
        r"مصروفاتي حسب الفئة \1",
        q,
    )
    q = re.sub(r"^كم انفقت في ", "كم انفقت ", q)
    intent = route(q, [])
    if intent:
        return Plan(intent.operation, q)
    if re.fullmatch(
        r"(how much did i spend|how much have i spent|my spending|صرفت كام|كم انفقت|مصروفاتي) (on|على|علي) ([\w .&’'/-]{1,100}) (this month|last month|الشهر ده|هذا الشهر|الشهر اللي فات|الشهر الماضي)",
        q,
    ):
        return Plan("total", q)
    by_category = re.fullmatch(
        r"(?:show )?my ([\w &'-]{1,40}) transactions above (\d{1,7}) egp (this month|last month)",
        q,
    )
    if by_category:
        return Plan(
            "transactions",
            q,
            minimum=int(by_category[2]) * 100,
            category=by_category[1],
        )
    match = re.fullmatch(
        r"(?:(?:show )?my transactions|وريني معاملاتي|معاملاتي)(?: (?:at|عند) ([\w &'-]{1,40}?))?(?: (?:above|فوق) (\d{1,7})(?: egp| جنيه)?)?(?: (last month|this month|الشهر ده|الشهر اللي فات|last two weeks|اخر اسبوعين))?",
        q,
    )
    if match:
        return Plan("transactions", q, match[1] or "", int(match[2] or 0) * 100)
    match = re.fullmatch(
        r"(?:when did i last pay|اخر مرة دفعت ل)(?: )?([\w &'-]{1,40}?)(?: كانت امتي| كانت امتى)?",
        q,
    )
    if match:
        return Plan("transactions", q, match[1])
    return Plan("help", q)
