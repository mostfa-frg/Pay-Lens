"""Offline retrieval over version-controlled public answers only. No customer index."""

import json
import math
import re
from collections import Counter
from pathlib import Path
from app.services.assistant import clean, Reply
from app.services.privacy import private

DOCS = json.loads(Path(__file__).with_name("help.json").read_text(encoding="utf8"))
# Sparse bilingual concept vectors. No provider or network calls.
GROUPS = [
    "scan upload photograph add attach ارفع اضيف اصور امسح",
    "receipt receipts invoice ايصال ايصالات فاتورة فواتير",
    "change update edit modify اغير اعدل",
    "card cards كارت بطاقة",
    "spending spend expenses انفاق صرف مصاريف",
    "limit limits حد حدود",
    "transfer transfers تحويل حوالة",
    "split share اقسم",
    "bill bills فاتورة",
    "account profile حساب حسابي",
    "protect secure احمي",
    "support helpdesk دعم",
    "failed fails فشل",
    "schedule delay اجل",
    "payment payments دفع",
    "categories category تصنيف",
    "duplicate duplicates twice مكرر مرتين",
    "lost missing ضاع",
]
STOP = set(
    "i a an my can do how the to is me you please could would in on for what if هل من في هو هي عايز ممكن ازاي انا لو يا".split()
)


def words(q):
    return [w.removeprefix("ال") for w in re.findall(r"\w+", clean(q)) if w not in STOP]


def embedding(tokens):
    return {i for i, g in enumerate(GROUPS) if set(tokens).intersection(g.split())}


INDEX = [(d, clean(q), words(q)) for d in DOCS for q in d["questions"]]
DF = Counter(w for _, _, tokens in INDEX for w in set(tokens))
AVG = sum(len(t) for _, _, t in INDEX) / len(INDEX)


def retrieve(raw):
    if private(raw):
        return []
    q = clean(raw)
    lang = "ar" if re.search("[ء-ي]", q) else "en"
    tokens = set(words(q))
    concept = embedding(tokens)
    scores = {}
    for doc, alias, terms in INDEX:
        if doc["language"] != lang:
            continue
        freq = Counter(terms)
        bm = sum(
            math.log(1 + (len(INDEX) - DF[t] + 0.5) / (DF[t] + 0.5))
            * freq[t]
            * 2.2
            / (freq[t] + 1.2 * (0.25 + 0.75 * len(terms) / AVG))
            for t in tokens
        )
        vec = embedding(terms)
        cos = len(concept & vec) / math.sqrt(max(1, len(concept) * len(vec)))
        covered = sum(t in freq or bool(embedding([t]) & vec) for t in tokens) / max(
            len(tokens), 1
        )
        score = (
            1
            if q == alias
            else min(
                0.94,
                0.35 * bm / (bm + 4)
                + 0.4 * cos
                + 0.25 * covered
                + (0.04 if concept == vec and len(vec) >= 2 else 0),
            )
        )
        if score > scores.get(doc["id"], {}).get("score", 0):
            scores[doc["id"]] = dict(doc=doc, score=score, coverage=covered)
    return sorted(scores.values(), key=lambda r: -r["score"])[:3]


def help_reply(q):
    hits = retrieve(q)
    if not hits:
        return None
    top = hits[0]
    if top["score"] < 1 and (
        top["coverage"] < 1
        or top["score"] < 0.79
        or len(words(q)) < 2
        or (len(hits) > 1 and top["score"] - hits[1]["score"] < 0.08)
    ):
        return None
    d = top["doc"]
    return Reply(
        status="answered",
        answer=d["answer"],
        source=f"EasyPay/help/v{d['version']}/{d['id']}",
        navigation=d["section"],
    )
