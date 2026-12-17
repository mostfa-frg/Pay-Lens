"""Trusted accounting backend only. This runs outside the read-only report service."""

from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from uuid import UUID
from app.services.assistant import clean
from bank.projection import Projection


@dataclass(frozen=True)
class Manifest:
    owner: UUID
    snapshot: UUID
    digest: str


def candidates(report: Projection):
    sets = defaultdict(list)
    for item in report.entries:
        sets[clean(item.merchant), item.day, item.minor].append(item)
    return [items for items in sets.values() if len(items) > 1]


def publish(
    connection, owner: UUID, report: Projection, confirmed_distinct=frozenset()
):
    """Pass a fresh transaction and only server-recorded review decisions. Caller commits."""
    manifest = Manifest(owner, report.snapshot, report.digest())
    report.verify(manifest, datetime.now(ZoneInfo("Africa/Cairo")).date())
    for group in candidates(report):
        counted = frozenset(item.id for item in group if item.counted)
        if len(counted) > 1 and counted not in confirmed_distinct:
            raise ValueError("Manual duplicate review required")
    cursor = connection.cursor()
    cursor.execute(
        "EXEC sys.sp_set_session_context @key=N'owner', @value=?, @read_only=1",
        str(owner),
    )
    cursor.execute(
        "INSERT INTO chat.Projections(owner,snapshot,payload) VALUES (?,?,?)",
        str(owner),
        str(report.snapshot),
        report.model_dump_json(),
    )
    return manifest
