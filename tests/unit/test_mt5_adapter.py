"""Unit tests for Mt5Adapter mapping — NO live terminal (uses FakeMt5).

Proves the ACL correctly maps the exact MT5 quirks the legacy bot got wrong
(VEK-1 F-A..G): None ≠ flat, the UNKNOWN taxonomy, is_close, filling decode.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from tests._fake_mt5 import FakeMt5
from vektorix.adapters.mt5 import Mt5Adapter
from vektorix.core.shared_kernel import (
    BrokerPositionId,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Quantity,
    Side,
)
from vektorix.ports.broker import (
    BrokerPort,
    FillingMode,
    OrderRequest,
    OrderType,
    RejectReason,
    SubmitOutcome,
    UnknownReason,
)


def _adapter(fake: FakeMt5 | None = None) -> Mt5Adapter:
    return Mt5Adapter(fake or FakeMt5(), login=123, password="x", server="Demo")


def _market_req() -> OrderRequest:
    return OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey("oi-1"),
        idempotency_tag=IdempotencyTag(magic=7, comment_tag="vx-1"),
    )


def _deal(entry: int, ticket: int = 1) -> SimpleNamespace:
    return SimpleNamespace(
        ticket=ticket,
        symbol="XAUUSD",
        type=0,
        volume=0.1,
        price=1900.0,
        time=1_700_000_000,
        order=10,
        position_id=20,
        magic=7,
        comment="vx-1",
        entry=entry,
    )


def _position() -> SimpleNamespace:
    return SimpleNamespace(
        ticket=20,
        symbol="XAUUSD",
        type=0,
        volume=0.1,
        price_open=1900.5,
        sl=1890.0,
        tp=1910.0,
        profit=0.0,
        swap=0.0,
        magic=7,
        comment="vx-1",
        time=1_700_000_000,
    )


# ── conformance ──────────────────────────────────────────────────────────────
def test_mt5_adapter_satisfies_broker_port() -> None:
    broker: BrokerPort = _adapter()  # structural (mypy)
    assert isinstance(broker, BrokerPort)  # runtime_checkable


# ── F-D / BP-1: None ≠ flat (the legacy phantom-closure bug) ─────────────────
def test_positions_none_is_unreachable_not_flat() -> None:
    fake = FakeMt5()
    fake._positions = None  # MT5 positions_get error
    res = _adapter(fake).list_positions()
    assert res.is_unreachable is True
    assert res.is_flat is False  # ← the legacy bug: None must NOT be treated as flat


def test_positions_empty_is_flat() -> None:
    fake = FakeMt5()
    fake._positions = ()
    res = _adapter(fake).list_positions()
    assert res.is_flat is True
    assert res.is_unreachable is False


def test_position_mapping_uses_ticket_as_position_id_and_decimal() -> None:
    fake = FakeMt5()
    fake._positions = (_position(),)
    pos = _adapter(fake).list_positions().items()[0]
    assert pos.position_id == "20"  # F-D: ticket is the durable join key
    assert pos.entry_price.value == Decimal("1900.5")  # exact (float→str→Decimal)
    assert pos.side is Side.BUY


def test_account_none_is_unreachable() -> None:
    fake = FakeMt5()
    fake._account = None
    assert _adapter(fake).get_account() is None


# ── F-A: UNKNOWN taxonomy ────────────────────────────────────────────────────
def test_order_send_none_is_unknown_no_dispatch() -> None:
    fake = FakeMt5()
    fake._next_order_result = None  # order_send returned None (IPC/library fail)
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.UNKNOWN
    assert r.unknown_reason is UnknownReason.NO_DISPATCH


def test_retcode_timeout_is_unknown_timeout() -> None:
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10012, order=0, deal=0, volume=0.0, comment="t"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.UNKNOWN
    assert r.unknown_reason is UnknownReason.TIMEOUT


def test_retcode_connection_is_unknown_connection_lost() -> None:
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10031, order=0, deal=0, volume=0.0, comment="c"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.unknown_reason is UnknownReason.CONNECTION_LOST


def test_retcode_done_is_accepted() -> None:
    r = _adapter().submit(_market_req())  # fake defaults to DONE(10009)
    assert r.outcome is SubmitOutcome.ACCEPTED
    assert r.order_ticket == "555"
    assert r.deal_ticket == "777"


def test_retcode_done_partial_is_partially_filled() -> None:
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10010, order=555, deal=0, volume=0.05, comment="p"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.PARTIALLY_FILLED
    assert r.filled_volume == Quantity(Decimal("0.05"))


def test_retcode_no_money_is_rejected() -> None:
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10019, order=0, deal=0, volume=0.0, comment="m"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.REJECTED
    assert r.reject_reason is RejectReason.NO_MONEY


def test_retcode_autotrading_disabled_is_distinct_reject() -> None:
    """NLV-W2 (live): 10027 = terminal 'Algo Trading' off. It is a definite REJECT,
    but the founder must see it as an operational gate (fix = toggle, not retry),
    NOT a generic OTHER reject."""
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10027, order=0, deal=0, volume=0.0, comment="AutoTrading disabled by client"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.REJECTED
    assert r.reject_reason is RejectReason.AUTOTRADING_DISABLED


def test_retcode_reject_is_distinct_reason() -> None:
    """10006 (broker-side generic reject) must be a distinct REJECT reason, not OTHER."""
    fake = FakeMt5()
    fake._next_order_result = SimpleNamespace(
        retcode=10006, order=0, deal=0, volume=0.0, comment="rejected"
    )
    r = _adapter(fake).submit(_market_req())
    assert r.outcome is SubmitOutcome.REJECTED
    assert r.reject_reason is RejectReason.REJECT


# ── F-E: order_check — retcode 0 = LIVE success (the money-blocking bug) ──────
def test_order_check_retcode_zero_is_ok_not_rejected() -> None:
    """LIVE order_check returns retcode 0 ('Done'), NOT 10009. The adapter must treat
    0 as a PASS — conflating it with DONE silently rejected every live order at the
    F-E gate so broker.submit() was never reached (invisible because the fake used to
    return 10009)."""
    fake = FakeMt5()
    fake._next_check_result = SimpleNamespace(retcode=0, comment="Done")
    assert _adapter(fake).check_order(_market_req()).rejected is False


def test_order_check_market_closed_is_rejected() -> None:
    """A real reject retcode (10018 MARKET_CLOSED) from order_check → rejected w/ reason."""
    fake = FakeMt5()
    fake._next_check_result = SimpleNamespace(retcode=10018, comment="Market closed")
    res = _adapter(fake).check_order(_market_req())
    assert res.rejected is True
    assert res.reason is RejectReason.MARKET_CLOSED


def test_order_check_none_is_rejected_not_greenlight() -> None:
    """order_check None = terminal unreachable — must NOT be a phantom 'check ok'."""
    fake = FakeMt5()
    fake._next_check_result = None
    assert _adapter(fake).check_order(_market_req()).rejected is True


# ── F-D / hedging: a close carries the MT5 `position` field ───────────────────
def test_close_order_sets_position_field_for_hedging() -> None:
    """A close (close_position_id set) must put `position` on the MT5 request, else a
    hedging account opens a REVERSAL instead of closing."""
    fake = FakeMt5()
    adapter = _adapter(fake)
    close_req = OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.SELL,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey("close-1"),
        idempotency_tag=IdempotencyTag(magic=7, comment_tag="vx-close"),
        close_position_id=BrokerPositionId("20"),
    )
    adapter.submit(close_req)
    assert fake.last_order_request["position"] == 20


def test_entry_order_has_no_position_field() -> None:
    """An entry (no close_position_id) must NOT carry `position` — it would mis-target."""
    fake = FakeMt5()
    _adapter(fake).submit(_market_req())
    assert "position" not in fake.last_order_request


# ── F-F: filling fallback when symbol spec is unavailable → RETURN (not IOC) ──
def test_filling_fallback_when_no_spec_is_return_not_ioc() -> None:
    """If symbol_info is None, negotiate must fall back to RETURN — guessing IOC would
    get retcode 10030 on a symbol that doesn't support IOC (live: EURUSD)."""
    fake = FakeMt5()
    fake._symbol = None  # symbol_info returns None → no spec
    adapter = _adapter(fake)
    req = OrderRequest(
        instrument=Instrument("EURUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.01")),
        client_key=IdempotencyKey("f-1"),
        idempotency_tag=IdempotencyTag(magic=7, comment_tag="vx-f"),
    )
    adapter.submit(req)
    assert fake.last_order_request["type_filling"] == fake.ORDER_FILLING_RETURN  # type: ignore[attr-defined]


# ── F-G: close-deal discriminator ────────────────────────────────────────────
def test_deal_entry_out_is_close() -> None:
    fake = FakeMt5()
    fake._deals = (_deal(entry=1),)  # DEAL_ENTRY_OUT
    out = _adapter(fake).get_deals_by_ticket(position_id=BrokerPositionId("20")).items()[0]
    assert out.is_close is True  # F-G: a close deal confirms a Case-B close (RC-1)

    fake._deals = (_deal(entry=0),)  # DEAL_ENTRY_IN
    entry = _adapter(fake).get_deals_by_ticket(position_id=BrokerPositionId("20")).items()[0]
    assert entry.is_close is False


# ── F-F: filling negotiation decode ──────────────────────────────────────────
@pytest.mark.parametrize(
    ("bitmask", "expected"),
    [(2, {FillingMode.IOC}), (1, {FillingMode.FOK}), (3, {FillingMode.FOK, FillingMode.IOC})],
)
def test_filling_mode_decode(bitmask: int, expected: set[FillingMode]) -> None:
    fake = FakeMt5()
    fake._symbol = SimpleNamespace(
        filling_mode=bitmask,
        digits=2,
        point=0.01,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
    )
    spec = _adapter(fake).get_symbol_spec(Instrument("XAUUSD"))
    assert spec is not None
    assert set(spec.filling_modes) == expected


# ── connection ───────────────────────────────────────────────────────────────
def test_connect_returns_connected_when_terminal_up() -> None:
    res = _adapter().connect()
    assert res.is_connected is True
