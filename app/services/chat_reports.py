"""Read pre-aggregated fixed-point totals. No access to banking tables."""

import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from time import time

from app.services.assistant import Category, Facts, Row, clean, unsafe, route


def report(root, owner, snapshot, question, today):
    if not root:
        raise ValueError
    base = Path(root).resolve(strict=True)
    path = base / f"{owner}.sqlite"
    if path.is_symlink() or not path.is_file():
        raise ValueError
    uid = str(owner)
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    ) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        meta = db.execute(
            "SELECT generated_at,currency FROM report WHERE singleton=1 AND owner=? AND snapshot=?",
            (uid, str(snapshot)),
        ).fetchone()
        if (
            not meta
            or not 0 <= time() - meta[0] <= 300
            or meta[1] not in {"EGP", "USD", "EUR", "SAR", "AED", "GBP", "QAR"}
        ):
            raise ValueError
        current = today.strftime("%Y-%m")
        previous = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        records = db.execute(
            "SELECT period,category_id,category_name,aliases,minor FROM spending WHERE owner=? AND period IN (?,?) ORDER BY period,category_id LIMIT 201",
            (uid, current, previous),
        ).fetchall()
    if len(records) > 200:
        raise ValueError
    categories = {}
    values = {current: {}, previous: {}}
    for month, cid, name, aliases, minor in records:
        cat = Category(id=cid, name=name, aliases=json.loads(aliases))
        if (
            unsafe(name)
            or categories.setdefault(cid, cat) != cat
            or type(minor) is not int
            or minor < 0
            or cid in values[month]
        ):
            raise ValueError
        values[month][cid] = minor
    cats = list(categories.values())
    query = route(clean(question), cats)
    if not query:
        return cats, None
    periods = {
        "both": [current, previous],
        "this_month": [current],
        "last_month": [previous],
    }[query.period]
    rows = []
    for month in periods:
        amounts = values[month]
        if not amounts:
            return cats, None
        if query.operation == "breakdown":
            items = amounts.items()
        elif query.category_id is None:
            items = [(None, sum(amounts.values()))]
        elif query.category_id in amounts:
            items = [(query.category_id, amounts[query.category_id])]
        else:
            return cats, None
        rows.extend(
            Row(period=month, category_id=k, currency=meta[1], amount=Decimal(v) / 100)
            for k, v in items
        )
    return cats, Facts(user_id=owner, query=query, rows=rows)
