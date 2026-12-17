"""Read-only tool outputs are returned as plain text."""

from collections import defaultdict
from decimal import Decimal
import re
from datetime import timedelta

from app.services.assistant import Chat, Facts, Row, Reply, answer, clean, route
from bank.projection import Projection


def analytics(p: Projection, plan, today, prior):
    ar = bool(re.search("[ء-ي]", plan.text))

    def say(en, arabic):
        return arabic if ar else en

    def money(n):
        return f"{Decimal(n) / 100:.2f} {p.currency}"

    def result(lines):
        return Reply(
            status="answered", answer="\n".join(lines), source="EasyPay/" + plan.tool
        ), None

    cats = p.categories
    now, prev = p.months
    q = plan.text
    if plan.tool == "follow":
        if prior is None or prior["tool"] not in ("total", "breakdown"):
            raise ValueError
        last = "last month" in q or "فات" in q
        term = next((c.name for c in cats if c.id == prior["category"]), None)
        if prior["category"] is not None and not term:
            raise ValueError
        q = say("my spending", "مصروفاتي")
        if term:
            q += say(" on ", " على ") + clean(term)
        if prior["tool"] == "breakdown":
            q = say("spending by category", "مصروفاتي حسب الفئة")
        q += (
            say(" last month", " الشهر اللي فات")
            if last
            else say(" this month", " الشهر ده")
        )
    if plan.tool in {"total", "breakdown", "compare", "follow"}:
        query = route(q, cats)
        if not query or (plan.tool != "follow" and query.operation != plan.tool):
            raise ValueError
        rows = []
        for m in {"both": p.months, "this_month": [now], "last_month": [prev]}[
            query.period
        ]:
            amounts = {c.id: a for c, a in zip(cats, m.amounts)}
            if query.operation != "breakdown":
                amounts = {query.category_id: amounts.get(query.category_id, m.control)}
            rows.extend(
                Row(
                    period=m.period,
                    amount=Decimal(v) / 100,
                    currency=p.currency,
                    category_id=k,
                )
                for k, v in amounts.items()
            )
        facts = Facts(user_id=p.owner, query=query, rows=rows)
        reply = answer(
            Chat(user_id=p.owner, question=q, categories=cats, facts=facts), today
        )
        if reply.status != "answered":
            raise ValueError
        return reply.model_copy(
            update={"request": None, "source": "EasyPay/monthly-report"}
        ), dict(tool=query.operation, category=query.category_id)
    if plan.tool == "insights":
        changes = sorted(
            zip(cats, [a - b for a, b in zip(now.amounts, prev.amounts)]),
            key=lambda x: abs(x[1]),
            reverse=True,
        )
        return result(
            [
                say(
                    "Month so far minus full previous month",
                    "الشهر حتى اليوم ناقص الشهر الماضي بالكامل",
                )
                + " · "
                + money(now.control - prev.control)
            ]
            + [f"{c.name}  {money(d)}" for c, d in changes[:5] if d]
        )
    if plan.tool == "budget":
        if p.budget is None:
            raise ValueError
        return result(
            [
                say("Budget", "الميزانية") + "  " + money(p.budget),
                say("Remaining", "المتبقي") + "  " + money(p.budget - now.control),
            ]
        )
    entries = sorted(p.entries, key=lambda x: x.day, reverse=True)
    posted = [x for x in entries if x.counted]

    def line(x):
        return f"{x.day.isoformat()}  {x.merchant}  {money(x.minor)}"

    empty = say(
        "No matches in this and the previous month.",
        "لا توجد نتائج في الشهر الحالي والسابق.",
    )
    if plan.tool == "receipts":
        return result(
            [
                line(x)
                + (
                    " · "
                    + (
                        say("counted", "محسوب")
                        if x.counted
                        else say("excluded", "غير محسوب")
                    )
                )
                for x in entries
                if x.origin == "receipt"
            ][:10]
            or [empty]
        )
    if plan.tool == "transactions":
        merchant = {"اوبر": "uber", "مترو": "metro"}.get(plan.term, plan.term)
        if ("egp" in q or "جنيه" in q) and p.currency != "EGP":
            raise ValueError
        month = (
            prev.period
            if q.endswith(("last month", "الشهر اللي فات"))
            else now.period
            if q.endswith(("this month", "الشهر ده"))
            else ""
        )
        matches = [
            c.id for c in cats if plan.category in map(clean, [c.name, *c.aliases])
        ]
        if plan.category and len(matches) != 1:
            raise ValueError
        cutoff = (
            today - timedelta(days=13)
            if q.endswith(("last two weeks", "اخر اسبوعين"))
            else None
        )
        limit = 1 if q.startswith(("when did", "اخر مرة")) else 10
        return result(
            [
                line(x)
                for x in posted
                if x.origin == "bank"
                and (not cutoff or x.day >= cutoff)
                and (not plan.category or x.category in matches)
                and x.day.isoformat().startswith(month)
                and (not plan.minimum or x.minor > plan.minimum)
                and (not plan.term or clean(x.merchant) == merchant)
            ][:limit]
            or [empty]
        )
    groups = defaultdict(list)
    duplicates = {}
    for x in entries:
        key = (clean(x.merchant), x.day, x.minor)
        if key in groups:
            duplicates[key] = line(x)
        groups[key].append(x)
    if plan.tool == "duplicates":
        return result(
            [
                say("Possible matches · review only", "تطابق محتمل للمراجعة"),
                *list(duplicates.values())[:10],
            ]
            if duplicates
            else [empty]
        )
    recent, old = defaultdict(list), defaultdict(list)
    for x in posted:
        (recent if x.day.isoformat().startswith(now.period) else old)[
            clean(x.merchant)
        ].append(x)
    recurring = []
    alerts = list(duplicates.values())
    for k in recent.keys() & old.keys():
        if len(old[k]) == len(recent[k]) == 1:
            a, b = recent[k][0], old[k][0]
            if 25 <= (a.day - b.day).days <= 35:
                recurring.append(line(a))
                if a.minor > b.minor:
                    alerts.append(line(a) + "  +" + money(a.minor - b.minor))
    if plan.tool == "recurring":
        return result(
            [
                say("Possible recurring payments", "مدفوعات متكررة محتملة"),
                *recurring[:10],
            ]
            if recurring
            else [empty]
        )
    if plan.tool == "alerts":
        from statistics import median

        baseline = [x.minor for values in old.values() for x in values]
        if len(baseline) >= 5:
            alerts.extend(
                line(x)
                for values in recent.values()
                for x in values
                if x.minor > 3 * median(baseline)
            )
        return result(
            [
                say(
                    "Review these patterns · no fraud decision",
                    "راجع الأنماط التالية، لا تثبت الاحتيال",
                ),
                *list(dict.fromkeys(alerts))[:10],
            ]
            if alerts
            else [empty]
        )
    raise ValueError
