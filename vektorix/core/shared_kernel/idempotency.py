"""Idempotency value objects.

MT5 has no native idempotency / client-order-id (VEK-1): the broker does not
dedup. Idempotency is therefore app-side and rests on two contracts:

* :class:`IdempotencyKey` — the deterministic, unique client key generated and
  persisted *before* submit (OL-1', write-ahead). Stable across retries of the
  SAME intent so a post-crash lookup can answer "did this order reach the broker".

* :class:`IdempotencyTag` — how that key is physically stamped onto a broker order
  so it survives in the broker's records and can be recovered during
  reconciliation: ``magic`` (a non-unique strategy/tier bucket filter) +
  ``comment_tag`` (a SHORT, truncation-resistant unique suffix — broker comments
  are length-limited and truncatable, VEK-1 F-B) + an optional ``position_id``
  linkage (the durable join key, F-D). magic alone is non-unique; comment alone is
  truncatable; together with position_id linkage they reconcile an UNKNOWN order.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ContractError
from .identifiers import BrokerPositionId

#: Conservative broker-comment budget. Real limits are broker-specific and
#: confirmed live (VEK-5 NLV-05); the contract keeps tags short by construction.
MAX_COMMENT_TAG_LEN = 31


@dataclass(frozen=True, slots=True)
class IdempotencyKey:
    """The deterministic, unique client key persisted before submit (OL-1')."""

    value: str

    def __post_init__(self) -> None:
        stripped = self.value.strip()
        if not stripped:
            raise ContractError("IdempotencyKey.value must be a non-empty string")
        # Normalize so whitespace drift can never break post-crash dedup matching.
        object.__setattr__(self, "value", stripped)


@dataclass(frozen=True, slots=True)
class IdempotencyTag:
    """How an :class:`IdempotencyKey` is stamped onto a broker order for recovery.

    ``magic`` is a non-unique filter; ``comment_tag`` is the short unique suffix;
    ``position_id_link`` optionally ties the intent to a known position. None of
    them is reliable alone — reconciliation matches on magic + comment_tag and
    confirms via the durable position_id linkage (VEK-2 BP-3/BP-4).
    """

    magic: int
    comment_tag: str
    position_id_link: BrokerPositionId | None = None

    def __post_init__(self) -> None:
        if self.magic < 0:
            raise ContractError(f"IdempotencyTag.magic must be >= 0, got {self.magic}")
        tag = self.comment_tag.strip()
        if not tag:
            raise ContractError("IdempotencyTag.comment_tag must be a non-empty string")
        if len(tag) > MAX_COMMENT_TAG_LEN:
            raise ContractError(
                f"IdempotencyTag.comment_tag must be <= {MAX_COMMENT_TAG_LEN} chars "
                f"(broker comments truncate, VEK-1 F-B), got {len(tag)}"
            )
        object.__setattr__(self, "comment_tag", tag)
