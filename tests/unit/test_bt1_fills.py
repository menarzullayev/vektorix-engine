"""BT-1 runner fills: gap, spread, slippage, next-open entry, margin (audit F-1 / F-4). Hand-computed on tiny bar lists."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest

from vektorix.backtest.runner import (
    _USD,
    LEGACY_BT1_FILLS,
    BacktestResult,
    BacktestRunner,
    BarFills,
)
from vektorix.core.risk import RiskParameters
from vektorix.core.shared_kernel import (
    Instrument,
    Money,
    Price,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
    Timestamp,
)
from vektorix.ports.market_data import Bar, Timeframe

X = Instrument("XAUUSD")
T0 = datetime(2024, 1, 1, tzinfo=UTC)
COSTS = BarFills(spread=D("0.5"), slippage=D("0.1"))


class Script:
    """Emits the given signals on the given bar numbers."""

    def __init__(self, plan: Mapping[int, tuple[Side, str | None, str | None]]) -> None:
        self.plan, self.k = plan, -1

    def on_bar(self, bar: Bar) -> Signal | None:
        self.k += 1
        if self.k not in self.plan:
            return None
        side, sl, tp = self.plan[self.k]
        return Signal(strategy_instance_id=StrategyInstanceId("s"), instrument=X, side=side, timestamp=bar.timestamp, requested_size=Quantity(D("1")),
                      sl_price=D(sl) if sl else None, tp_price=D(tp) if tp else None)


def run(tmp_path: Path, bars: list[tuple[str, str, str, str]], plan: Mapping[int, tuple[Side, str | None, str | None]],
        **kw: Any) -> BacktestResult:
    big = Money(D("1000000000"), _USD)
    out = [Bar(X, Timeframe.H1, Timestamp(T0 + timedelta(hours=i)), Price(D(b[0])), Price(D(b[1])), Price(D(b[2])), Price(D(b[3]))) for i, b in enumerate(bars)]
    return BacktestRunner(db_path=tmp_path / "bt.sqlite", instrument=X, initial_balance=Money(D(kw.pop("balance", "10000")), _USD),
                          risk_params=RiskParameters(big, D(0), big, D(1), Quantity(D("1000"))),
                          strategy=Script(plan), bars=out, **kw).run()


FLAT = ("100", "101", "99", "100")


def test_long_enters_at_the_next_open_at_the_ask_with_slippage(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, ("102", "103", "101", "102")], {0: (Side.BUY, "95", None)}, fills=COSTS)
    t = r.trades[0]
    assert (t.entry_price, t.exit_price, t.exit_reason) == (D("102.6"), D("101.9"), "END_OF_DATA")
    assert t.open_ts.value == T0 + timedelta(hours=1)


def test_long_stop_fills_at_the_level_minus_slippage_or_at_the_gap_open(tmp_path: Path) -> None:
    hit = run(tmp_path, [FLAT, FLAT, ("100", "100", "94", "96")], {0: (Side.BUY, "95", None)}, fills=COSTS)
    assert (hit.trades[0].exit_price, hit.trades[0].exit_reason) == (D("94.9"), "SL")


def test_long_gap_through_the_stop_fills_at_the_open(tmp_path: Path) -> None:
    gap = run(tmp_path, [FLAT, FLAT, ("90", "96", "89", "92")], {0: (Side.BUY, "95", None)}, fills=COSTS)
    assert gap.trades[0].exit_price == D("89.9")


def test_short_stop_is_triggered_by_the_ask(tmp_path: Path) -> None:
    # bid high 104.6 + spread 0.5 reaches the 105 stop although the bid never does
    r = run(tmp_path, [FLAT, FLAT, ("100", "104.6", "100", "101")], {0: (Side.SELL, "105", None)}, fills=COSTS)
    t = r.trades[0]
    assert (t.entry_price, t.exit_price, t.exit_reason) == (D("99.9"), D("105.1"), "SL")


def test_short_gap_through_the_stop_fills_at_the_ask_open(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, FLAT, ("110", "111", "104", "110")], {0: (Side.SELL, "105", None)}, fills=COSTS)
    assert r.trades[0].exit_price == D("110.6")


def test_target_is_a_limit_and_the_stop_wins_inside_one_bar(tmp_path: Path) -> None:
    plan = {0: (Side.BUY, "95", "105")}
    r = run(tmp_path, [FLAT, FLAT, ("100", "108", "99", "107")], plan, fills=COSTS)
    assert (r.trades[0].exit_price, r.trades[0].exit_reason) == (D("105"), "TP")


def test_stop_wins_over_the_target_inside_one_bar(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, ("100", "108", "94", "107")], {0: (Side.BUY, "95", "105")}, fills=COSTS)
    assert r.trades[0].exit_reason == "SL"  # the entry bar itself is checked too


def test_an_entry_whose_stop_is_already_passed_at_the_open_is_skipped(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, ("94", "96", "93", "95")], {0: (Side.BUY, "95", None)}, fills=COSTS)
    assert r.trade_count == 0 and r.entries_beyond_stop == 1


def test_reversal_closes_and_reopens_at_the_next_open(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, FLAT, ("103", "104", "102", "103")], {0: (Side.BUY, None, None), 1: (Side.SELL, None, None)}, fills=COSTS)
    assert [(t.exit_price, t.exit_reason) for t in r.trades] == [(D("102.9"), "REVERSAL"), (D("103.6"), "END_OF_DATA")]
    assert r.trades[1].entry_price == D("102.9")


def test_a_second_signal_on_the_same_side_does_not_replace_the_open_position(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, FLAT, FLAT, FLAT], {0: (Side.BUY, "95", None), 1: (Side.BUY, "98", None)}, fills=COSTS)
    assert r.trade_count == 1 and r.trades[0].exit_reason == "END_OF_DATA"


def test_the_default_is_gap_honest_and_the_summary_warns_about_zero_costs(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, FLAT, ("90", "96", "89", "92")], {0: (Side.BUY, "95", None)})
    assert r.trades[0].exit_price == D("90")
    assert "NO SPREAD / SLIPPAGE" in r.summary()


def test_the_old_behaviour_needs_its_explicit_name(tmp_path: Path) -> None:
    r = run(tmp_path, [FLAT, ("90", "96", "89", "92")], {0: (Side.BUY, "95", None)}, fills=LEGACY_BT1_FILLS)
    assert (r.trades[0].entry_price, r.trades[0].exit_price) == (D("100"), D("95"))
    assert "LEGACY" in r.summary()


@pytest.mark.parametrize(("balance", "trades"), [("1007", 0), ("1008", 1)])
def test_an_entry_is_rejected_when_the_margin_is_not_covered_at_the_stop(tmp_path: Path, balance: str, trades: int) -> None:
    # fill 100.6, 1 lot of 100 units, leverage 20: margin 503; loss at the 95.56 stop 504 -> 1007 needed, strictly more
    r = run(tmp_path, [FLAT, FLAT], {0: (Side.BUY, "95.56", None)}, fills=COSTS, contract_size=D("100"), leverage=D("20"), balance=balance)
    assert (r.trade_count, r.margin_rejects) == (trades, 1 - trades)


def test_costs_must_not_be_negative() -> None:
    with pytest.raises(ValueError):
        BarFills(spread=D("-1"), slippage=D(0))


def test_every_old_script_names_the_legacy_fills() -> None:
    """The bt* scripts published numbers under the old fills; each must bind them by name, also through a class argument."""
    calls = 0
    for path in sorted((Path(__file__).parents[2] / "scripts").glob("bt*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            kw = {k.arg: k.value for k in node.keywords}
            if not {"db_path", "strategy", "bars"} <= kw.keys():
                continue
            calls += 1
            fills = kw.get("fills")
            assert isinstance(fills, ast.Name) and fills.id == "LEGACY_BT1_FILLS", f"{path.name}:{node.lineno}"
    assert calls >= 12
