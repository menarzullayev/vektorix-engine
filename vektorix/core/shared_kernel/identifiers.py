"""Strongly-named identifier aliases.

Distinct ``NewType`` aliases stop the type checker from silently mixing a broker
order ticket with a position ticket, or a local domain id with a broker id — a
real source of the legacy ``order_ticket == position_id`` conflation (VEK-2 BP-5).

All ids are opaque strings at the contract level. Adapters convert broker-native
representations (e.g. MT5 integer tickets) to/from these strings at the ACL
boundary; the Core never depends on a broker's id type.
"""

from __future__ import annotations

from typing import NewType

# ── Domain identities (local-authoritative) ──────────────────────────────────
TenantId = NewType("TenantId", str)
AccountId = NewType("AccountId", str)
ProviderId = NewType("ProviderId", str)
StrategyInstanceId = NewType("StrategyInstanceId", str)
OrderIntentId = NewType("OrderIntentId", str)

# ── Broker identities (broker-authoritative truth) ───────────────────────────
# These are the three DISTINCT broker tickets. They MUST NOT be conflated
# (BP-5 / F-D): position_id is the durable lifelong join key, an order ticket is
# not a position, and a deal ticket is a fill event.
BrokerOrderId = NewType("BrokerOrderId", str)
BrokerDealId = NewType("BrokerDealId", str)
BrokerPositionId = NewType("BrokerPositionId", str)

# ── Audit / integration ──────────────────────────────────────────────────────
EventId = NewType("EventId", str)
CorrelationId = NewType("CorrelationId", str)
