"""JSON serialization for snapshots and outbox payloads.

The Core's value objects carry :class:`~decimal.Decimal` (money/price/quantity)
and tz-aware ``datetime`` (timestamps) — neither survives a naive ``json.dumps``.
This codec round-trips them losslessly via tagged objects, so a snapshot written
today deserializes to the exact same Decimal/datetime later (no float drift).

Decimals are tagged ``{"$dec": "..."}`` and datetimes ``{"$ts": "<iso>"}``. Plain
JSON primitives pass through unchanged.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any


def _default(obj: object) -> Any:
    if isinstance(obj, Decimal):
        if not obj.is_finite():
            raise ValueError(f"refusing to serialize non-finite Decimal {obj}")
        return {"$dec": str(obj)}
    if isinstance(obj, datetime):
        if obj.tzinfo is None:
            raise ValueError("refusing to serialize a naive datetime")
        return {"$ts": obj.isoformat()}
    raise TypeError(f"cannot serialize {type(obj).__name__}")


def _object_hook(d: dict[str, Any]) -> Any:
    if len(d) == 1:
        if "$dec" in d:
            return Decimal(d["$dec"])
        if "$ts" in d:
            return datetime.fromisoformat(d["$ts"])
    return d


def to_json(value: object) -> str:
    """Serialize a primitive structure (with Decimal/datetime) to a JSON string."""
    return json.dumps(value, default=_default, separators=(",", ":"), sort_keys=True)


def from_json(payload: str) -> Any:
    """Deserialize a JSON string back to primitives + Decimal/datetime."""
    return json.loads(payload, object_hook=_object_hook)
