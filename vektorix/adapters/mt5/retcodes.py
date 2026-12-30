"""MT5 trade retcodes (protocol constants) + the SubmitResult mapping (VEK-1 F-A).

These are the MetaTrader5 ``TRADE_RETCODE_*`` values. We compare against the raw
integers (not ``mt5.TRADE_RETCODE_*``) so the mapping logic is testable without the
MetaTrader5 package and is pinned to the wire protocol. The UNKNOWN split is the
heart of the broker-truth boundary: a lost ack (None / TIMEOUT / CONNECTION) is
NEVER assumed filled or failed.
"""

from __future__ import annotations

# success / placement
DONE = 10009
DONE_PARTIAL = 10010
PLACED = 10008
# order_check() success sentinel — DISTINCT from order_send's DONE(10009). A passing
# order_check returns retcode 0 (empirically confirmed live: XAUUSD order_check ->
# retcode=0 'Done'). Conflating this with DONE silently rejected EVERY live order at
# the F-E pre-validation gate (the FakeMt5 returned 10009, hiding it in tests).
CHECK_OK = 0
# true-UNKNOWN (reached server, answer lost) — high duplicate risk (F-A)
TIMEOUT = 10012
CONNECTION = 10031
# definite rejections (no position created)
REQUOTE = 10004
REJECT = 10006
PRICE_OFF = 10021
INVALID_FILL = 10030
NO_MONEY = 10019
INVALID_VOLUME = 10014
INVALID_PRICE = 10015
MARKET_CLOSED = 10018
TRADE_DISABLED = 10017
INVALID_PARAMS = 10013
# operational gate: algo-trading switched off (NOT a code/order fault). The founder
# must see this distinctly from a generic reject — the fix is a terminal/account
# toggle, not a retry. CLIENT = the terminal's "Algo Trading" button is off;
# SERVER = the broker disabled automated trading on the account. (NLV-W2 empirical.)
CLIENT_DISABLES_AT = 10027
SERVER_DISABLES_AT = 10026

_REJECT_REASONS: dict[int, str] = {
    REQUOTE: "REQUOTE",
    REJECT: "REJECT",  # broker-side generic rejection (10006) — was silently OTHER
    PRICE_OFF: "PRICE_OFF",
    INVALID_FILL: "INVALID_FILL",
    NO_MONEY: "NO_MONEY",
    INVALID_VOLUME: "INVALID_VOLUME",
    INVALID_PRICE: "INVALID_PRICE",
    MARKET_CLOSED: "MARKET_CLOSED",
    TRADE_DISABLED: "TRADE_DISABLED",
    INVALID_PARAMS: "INVALID_PARAMS",
    CLIENT_DISABLES_AT: "AUTOTRADING_DISABLED",
    SERVER_DISABLES_AT: "AUTOTRADING_DISABLED_SERVER",
}


def reject_reason_name(retcode: int) -> str:
    return _REJECT_REASONS.get(retcode, "OTHER")
