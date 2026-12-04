"""Source adapters: whatever accounting software a business uses → Business Snapshot.

Registered sources:

* ``mitrabooks`` — live MitraBooks ledger (when the tenant has the business module).
* ``upload``     — an Excel workbook exported from any software (Tally, Busy, Zoho,
                   QuickBooks, Marg, Excel …), stored as the tenant's latest snapshot.

``data_source="auto"`` prefers live MitraBooks books and falls back to the latest
upload. New sources (Tally live, Zoho/QuickBooks APIs) plug in here; agents never
change.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.modules.office_ai.agents import store
from app.modules.office_ai.agents.snapshot import SnapshotError, normalize_snapshot
from app.modules.office_ai.agents.sources import mitrabooks

DATA_SOURCES = ("auto", "mitrabooks", "upload")


def describe_sources(tenant: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": "mitrabooks", "label": "MitraBooks (live)", "available": mitrabooks.is_available(tenant)},
        {"key": "upload", "label": "Excel upload (Tally, Busy, Zoho, QuickBooks, any software)", "available": True},
    ]


async def _from_upload(tenant_id: str) -> dict[str, Any]:
    doc = await store.get_uploaded_snapshot(tenant_id=tenant_id)
    if not doc:
        raise SnapshotError("no data uploaded yet: upload your books summary workbook, or connect MitraBooks")
    snap = dict(doc["snapshot"])
    snap["uploaded_at"] = doc.get("uploaded_at")
    return snap


async def resolve_snapshot(
    *,
    tenant_id: str,
    tenant: dict[str, Any],
    data_source: str,
    as_of: date,
    session_factory=None,
) -> dict[str, Any]:
    """Return a normalised snapshot from the configured source.

    ``session_factory`` is an async-sessionmaker for the MitraBooks ledger; it is
    only opened when the MitraBooks source is actually used.
    """
    source = data_source if data_source in DATA_SOURCES else "auto"
    use_books = source == "mitrabooks" or (source == "auto" and mitrabooks.is_available(tenant))
    if source == "mitrabooks" and not mitrabooks.is_available(tenant):
        raise SnapshotError("MitraBooks is not enabled for this organisation; choose the Excel upload source")

    if use_books:
        if session_factory is None:
            raise SnapshotError("the MitraBooks ledger is not reachable right now")
        async with session_factory() as session:
            raw = await mitrabooks.build_raw_snapshot(tenant_id=tenant_id, session=session, as_of=as_of)
        return normalize_snapshot(raw)

    snap = await _from_upload(tenant_id)
    uploaded_at = snap.pop("uploaded_at", None)
    normalized = normalize_snapshot(snap)
    normalized["uploaded_at"] = uploaded_at
    return normalized
