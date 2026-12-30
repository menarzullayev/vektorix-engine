"""W1 swap (interest-differential model) and the unchanged SWAP0 / SWAPCUR / SWAP2X (bit for bit)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest

from tests.fixtures import f1_scenarios as s1
from tests.fixtures import f2_scenarios as s2
from tests.fixtures import f3_scenarios as s3
from tests.fixtures import f4_scenarios as s4
from tests.unit import _family_synth as fs
from vektorix.backtest import costs as cm
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f3_reference as f3
from vektorix.backtest import f4_reference as f4
from vektorix.backtest import family_trials as ft
from vektorix.backtest import w1_swap as w1

DCC = 360


def ms(y: int, m: int, d: int, h: int = 0) -> int:
    return int(datetime(y, m, d, h, tzinfo=UTC).timestamp()) * 1000


def rates_csv(tmp_path: Path) -> Path:
    return fs.write_rates(tmp_path / "rates.csv")


def costs(tmp_path: Path, symbol: str = "EURUSD", m: float = 0.01, first=(2017, 3, 6), last=(2017, 3, 24)) -> w1.W1Costs:
    cfg = w1.W1Config(w1.PolicyRates.from_csv(rates_csv(tmp_path)), {symbol: m})
    times, weights = cm.rollovers(ms(*first), ms(*last))
    return w1.W1Costs(cm.scenario("SS06A", "SWAP0", symbol), times, weights, cfg, symbol)


# ---------------------------------------------------------------------------------------------------------------- the rate table


def test_rate_table_is_a_step_function_of_the_effective_date(tmp_path: Path) -> None:
    r = w1.PolicyRates.from_csv(rates_csv(tmp_path))
    assert r.rate_on("USD", date(2017, 3, 15)) == pytest.approx(0.00375)  # the midpoint of 0.25..0.50 %
    assert r.rate_on("USD", date(2017, 3, 16)) == pytest.approx(0.00875)  # in effect ON its effective date
    assert r.rate_on("EUR", date(2016, 3, 15)) == pytest.approx(-0.0030) and r.rate_on("EUR", date(2016, 3, 16)) == pytest.approx(-0.0040)
    assert r.rate_on("GBP", date(2020, 1, 1)) == pytest.approx(0.0025) and len(r.sha256) == 64
    with pytest.raises(w1.RatesError, match="no USD policy rate in effect"):
        r.rate_on("USD", date(2015, 12, 16))
    with pytest.raises(w1.RatesError, match="no policy rate for JPY"):
        r.rate_on("JPY", date(2017, 1, 1))


def test_the_real_rate_table_loads_and_covers_the_is_period() -> None:
    path = Path("<PROJECT_ROOT>/data/reference/policy_rates.csv")
    if not path.is_file():
        pytest.skip("data/reference/policy_rates.csv is not present")
    r = w1.PolicyRates.from_csv(path)
    for cur in ("USD", "EUR", "GBP"):
        assert -0.01 < r.rate_on(cur, date(2016, 10, 3)) < 0.06 and -0.01 < r.rate_on(cur, date(2021, 12, 31)) < 0.06
    assert r.rate_on("USD", date(2021, 6, 1)) == pytest.approx(0.00125)  # 0.00 .. 0.25 midpoint, written in the file as `rate`
    assert r.rate_on("GBP", date(2021, 6, 1)) == pytest.approx(0.001) and r.rate_on("EUR", date(2021, 6, 1)) == pytest.approx(-0.005)


def test_the_real_rate_table_is_pinned_on_the_dates_of_the_is_period() -> None:
    """D-114 L-10: known changes of the three banks, taken from the public record (Fed target midpoint, ECB deposit rate, BoE Bank Rate)."""
    path = Path("<PROJECT_ROOT>/data/reference/policy_rates.csv")
    if not path.is_file():
        pytest.skip("data/reference/policy_rates.csv is not present")
    r = w1.PolicyRates.from_csv(path)
    pins = {"USD": [("2016-10-03", 0.375), ("2016-12-14", 0.375), ("2016-12-15", 0.625), ("2017-03-15", 0.625), ("2017-03-16", 0.875),
                    ("2018-12-19", 2.125), ("2018-12-20", 2.375), ("2020-03-02", 1.625), ("2020-03-04", 1.125), ("2020-03-16", 0.125), ("2021-12-31", 0.125)],
            "EUR": [("2016-03-15", -0.30), ("2016-03-16", -0.40), ("2019-09-17", -0.40), ("2019-09-18", -0.50), ("2021-12-31", -0.50)],
            "GBP": [("2016-08-03", 0.50), ("2016-08-04", 0.25), ("2017-11-01", 0.25), ("2017-11-02", 0.50), ("2020-03-18", 0.25), ("2020-03-19", 0.10),
                    ("2021-12-15", 0.10), ("2021-12-16", 0.25)]}
    for cur, rows in pins.items():
        for day, pct in rows:
            assert r.rate_on(cur, date.fromisoformat(day)) == pytest.approx(pct / 100.0), (cur, day)


def test_a_table_with_missing_columns_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("bank,effective,rate\nFED,2017-01-01,1.0\n", encoding="utf-8")
    with pytest.raises(w1.RatesError, match="columns"):
        w1.PolicyRates.from_csv(bad)


# ---------------------------------------------------------------------------------------------------------------- the formula


def test_long_plus_short_is_minus_two_nominal_m_over_dcc_per_weight(tmp_path: Path) -> None:
    c = costs(tmp_path)
    open_ms, close_ms = ms(2017, 3, 6, 12), ms(2017, 3, 10, 12)  # Monday noon -> Friday noon: Mon..Thu rollovers, weights 1+1+3+1
    steps, step_value, price = 7, 100_000 * 0.01 / 1e5, 110_000
    wl, long_ = c.swap_for(1, open_ms, close_ms, steps, step_value, price)
    ws, short = c.swap_for(-1, open_ms, close_ms, steps, step_value, price)
    nominal = price * steps * step_value
    assert wl == ws == 6
    assert long_ + short == pytest.approx(-2 * nominal * 0.01 / DCC * 6, rel=1e-12)
    assert long_ + short < 0  # a two-sided position never earns a swap


def test_each_side_uses_its_own_rate_differential(tmp_path: Path) -> None:
    c = costs(tmp_path)
    steps, step_value, price = 1, 1.0, 100_000
    rb, rq, m = -0.0040, 0.00375, 0.01  # EUR, USD on 2017-03-07 (Tuesday); the ECB cut to -0.40 % in 2016-03
    _, long_ = c.swap_for(1, ms(2017, 3, 7, 12), ms(2017, 3, 8, 12), steps, step_value, price)  # crosses the Tuesday rollover, weight 1
    _, short = c.swap_for(-1, ms(2017, 3, 7, 12), ms(2017, 3, 8, 12), steps, step_value, price)
    assert long_ == pytest.approx(price * (rb - rq - m) / DCC) and short == pytest.approx(price * (rq - rb - m) / DCC)


def test_wednesday_counts_three_times(tmp_path: Path) -> None:
    c = costs(tmp_path)
    args = (1, 1.0, 100_000)
    w_tue, s_tue = c.swap_for(1, ms(2017, 3, 7, 12), ms(2017, 3, 8, 12), *args)  # the Tuesday rollover
    w_wed, s_wed = c.swap_for(1, ms(2017, 3, 8, 12), ms(2017, 3, 9, 12), *args)  # the Wednesday rollover
    assert (w_tue, w_wed) == (1, 3) and s_wed == pytest.approx(3 * s_tue)
    assert c.swap_for(1, ms(2017, 3, 9, 12), ms(2017, 3, 9, 13), *args) == (0, 0.0)  # no rollover crossed
    assert c.swap_for(1, ms(2017, 3, 10, 22), ms(2017, 3, 13, 23), *args)[0] == 1  # Friday after 17:00 NY -> Monday night: only the Monday rollover (no weekend rollover)


def test_the_rate_change_is_applied_to_the_day_it_takes_effect(tmp_path: Path) -> None:
    c = costs(tmp_path)
    nominal_args = (1, 1.0, 100_000)
    eur, m = -0.0040, 0.01
    _, wed = c.swap_for(1, ms(2017, 3, 15, 12), ms(2017, 3, 16, 12), *nominal_args)  # Wednesday 15 March rollover, weight 3: in the SYNTHETIC table the Fed is still at 0.375 % (the real table has 0.625 %)
    _, thu = c.swap_for(1, ms(2017, 3, 16, 12), ms(2017, 3, 17, 12), *nominal_args)  # Thursday 16 March: FED 0.875 % in effect, weight 1
    assert wed == pytest.approx(100_000 * 3 * (eur - 0.00375 - m) / DCC)
    assert thu == pytest.approx(100_000 * 1 * (eur - 0.00875 - m) / DCC)


def test_gold_has_no_base_rate(tmp_path: Path) -> None:
    c = costs(tmp_path, "XAUUSD", 0.02)
    _, long_ = c.swap_for(1, ms(2017, 3, 7, 12), ms(2017, 3, 8, 12), 1, 1.0, 100_000)
    _, short = c.swap_for(-1, ms(2017, 3, 7, 12), ms(2017, 3, 8, 12), 1, 1.0, 100_000)
    assert long_ == pytest.approx(100_000 * (0.0 - 0.00375 - 0.02) / DCC) and short == pytest.approx(100_000 * (0.00375 - 0.02) / DCC)


def test_the_nominal_comes_from_the_raw_entry_price() -> None:
    from math import isclose

    # step_value = contract * lot_step / 10**digits; nominal = price_points * steps * step_value = price * lots * contract
    price_points, steps, digits = 110_000, 25, 5
    step_value = 100_000 * 0.01 / 10**digits
    assert isclose(price_points * steps * step_value, (price_points / 10**digits) * (steps * 0.01) * 100_000)


def test_m_and_symbol_validation(tmp_path: Path) -> None:
    rates = w1.PolicyRates.from_csv(rates_csv(tmp_path))
    with pytest.raises(ValueError, match="m of EURUSD must be >= 0"):
        w1.W1Config(rates, {"EURUSD": -0.001})
    with pytest.raises(ValueError, match="unknown instrument"):
        w1.W1Config(rates, {"USDJPY": 0.0})
    cfg = w1.W1Config(rates, {"EURUSD": 0.0})
    with pytest.raises(ValueError, match="no m for GBPUSD"):
        w1.W1Costs(cm.scenario("SS06A", "SWAP0", "GBPUSD"), [], [], cfg, "GBPUSD")
    assert w1.parse_m_args(["EURUSD=0.01", "XAUUSD=0.02"]) == {"EURUSD": 0.01, "XAUUSD": 0.02}
    for bad in ("EURUSD", "USDJPY=1", "EURUSD:1"):
        with pytest.raises(ValueError, match="SYMBOL=value"):
            w1.parse_m_args([bad])


def test_m_file_accepts_a_plain_mapping_or_a_calibration_output(tmp_path: Path) -> None:
    plain = tmp_path / "p.json"
    plain.write_text(json.dumps({"EURUSD": 0.01}), encoding="utf-8")
    m, meta = w1.load_m_file(plain)
    assert m == {"EURUSD": 0.01} and len(meta["sha256"]) == 64 and "mode" not in meta
    cal = tmp_path / "c.json"
    cal.write_text(json.dumps({"mode": "nominal_fallback", "status": "PRELIMINARY_NOT_FINAL", "m": {"EURUSD": 0.009, "XAUUSD": 0.02}}), encoding="utf-8")
    m, meta = w1.load_m_file(cal)
    assert m == {"EURUSD": 0.009, "XAUUSD": 0.02} and meta["mode"] == "nominal_fallback" and meta["status"] == "PRELIMINARY_NOT_FINAL"


# ---------------------------------------------------------------------------------------------------------------- W0 / W2 unchanged


def test_legacy_swaps_return_exactly_swap_weight_then_swap_usd() -> None:
    rng = np.random.default_rng(5)
    times, weights = cm.rollovers(ms(2017, 3, 1), ms(2017, 5, 1))
    for swap in ("SWAP0", "SWAPCUR", "SWAP2X"):
        for symbol in ("EURUSD", "GBPUSD", "XAUUSD"):
            c = cm.Costs(cm.scenario("SS06A", swap, symbol), times, weights)
            for _ in range(200):
                a = ms(2017, 3, 1) + int(rng.integers(0, 40 * 86_400_000))
                b = a + int(rng.integers(0, 15 * 86_400_000))
                steps, side, price = int(rng.integers(1, 500)), int(rng.choice([-1, 1])), int(rng.integers(1000, 4_000_000))
                sv = 0.01 * 100_000 / 1e5
                weight = c.swap_weight(a, b)
                assert c.swap_for(side, a, b, steps, sv, price) == (weight, c.swap_usd(side, weight, steps, sv))  # == : the same float


#: sha256 (first 16) of repr((events, days, costs)) of the reference logs on the random-walk fixtures, SS06B x each legacy swap, computed with the
#: code BEFORE ``swap_for`` existed (commit 19ca47d). The engines must keep producing these bytes.
LEGACY_DIGESTS = {
    ("F1", "SWAP0"): "775f4b3d37a025db", ("F1", "SWAPCUR"): "1e990ed8dc5c8f31", ("F1", "SWAP2X"): "2b7a741b48cc19d9",
    ("F2", "SWAP0"): "eb0cdd3f21871562", ("F2", "SWAPCUR"): "b5aea710dd99ad54", ("F2", "SWAP2X"): "e957b2b02b716f02",
    ("F3", "SWAP0"): "d1441753511c9b09", ("F3", "SWAPCUR"): "8e716df6824dc7cb", ("F3", "SWAP2X"): "ffccd34ada6fc4ed",
    ("F4", "SWAP0"): "d1e1bd9b2d83663b", ("F4", "SWAPCUR"): "7a0fec9bd28f1180", ("F4", "SWAP2X"): "528f73090733fc23"}


@pytest.mark.parametrize(("family", "swap"), sorted(LEGACY_DIGESTS))
def test_the_four_reference_engines_are_byte_identical_for_swap0_swapcur_swap2x(family: str, swap: str) -> None:
    mod, sc, var = {"F1": (f1, s1.random_walk(3, days=40, step=60), f1.Variant.of(1.0)),
                    "F2": (f2, s2.random_walk(3, days=70, step=60), f2.Variant.of(1.0)),
                    "F3": (f3, s3.random_walk(3, days=100, step=60), f3.Variant.of(1.0)),
                    "F4": (f4, s4.random_walk(3, days=90, step=60), f4.Variant.of(10))}[family]
    s = cm.scenario("SS06B", swap, "EURUSD")
    bid, ask = cm.stress_ticks(sc.bid, sc.ask, s.spread_mult)
    t, w = cm.rollovers(int(sc.ts[0]), int(sc.ts[-1]))
    kw = {"signal_bid": sc.bid} | ({"signal_ask": sc.ask} if family == "F1" else {})
    log = mod.run(sc.ts, bid, ask, sc.windows, sc.spec, var, costs=cm.Costs(s, t, w), **kw)
    assert hashlib.sha256(repr((log.events, log.days, log.costs)).encode()).hexdigest()[:16] == LEGACY_DIGESTS[(family, swap)]


# ---------------------------------------------------------------------------------------------------------------- inside a run


def test_f4_holds_over_rollovers_so_w1_books_a_swap_that_reconciles(tmp_path: Path) -> None:
    sc = fs.scenario("F4", date(2017, 3, 1))
    cfg = w1.W1Config(w1.PolicyRates.from_csv(rates_csv(tmp_path)), {"EURUSD": 0.01})
    exe = ft.execute("F4", "EURUSD", "10", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "W1", w1=cfg)
    legacy = ft.execute("F4", "EURUSD", "10", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAP0")
    trades = ft.trades_of(exe.log, "EURUSD", 5)
    assert len(trades) > 0 and exe.scenario == "SS06A-W1"
    assert any(t.swap_usd != 0.0 for t in trades) and all(t.swap_weight >= 1 for t in trades)
    assert ft.reconcile_family(trades, exe.costs).ok
    # the same orders and fills as the swap-free view (the swap is booked at close and never changes a decision) ...
    assert exe.log.events == legacy.log.events and exe.log.days == legacy.log.days
    # ... and only the swap column of the costs differs
    assert [c[:4] for c in exe.log.costs] == [c[:4] for c in legacy.log.costs] and [c[5] for c in exe.log.costs] == [c[5] for c in legacy.log.costs]
    assert all(c[4] == 0.0 for c in legacy.log.costs) and any(c[4] != 0.0 for c in exe.log.costs)


def test_w1_needs_its_configuration_and_swap0_view_is_untouched_by_it() -> None:
    sc = fs.scenario("F1", date(2017, 3, 1))
    with pytest.raises(ValueError, match="needs the W1 configuration"):
        ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "W1")
