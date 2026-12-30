"""F6 (volatility expansion after compression): signal layer, de-seasonalisation, overlap, sizing, walk-forward, registry.

Synthetic data only; no market data, no performance figure. Look-ahead tests change the future and require the past to stay put.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from vektorix.backtest import f6_overlap as ov
from vektorix.backtest import f6_seasonality as se
from vektorix.backtest import f6_signals as sg
from vektorix.backtest import f6_sizing as sz
from vektorix.backtest import f6_trials as tr
from vektorix.backtest import f6_walkforward as wf

H4 = sg.H4_MS
NY = ZoneInfo("America/New_York")


def grid(weeks: int, start: datetime = datetime(2017, 1, 1, 17, tzinfo=NY)) -> np.ndarray:
    """H4 bar opens (UTC ms): Sunday 17:00 NY .. Friday 13:00 NY bar, 30 bars a week, weekend closed."""
    out: list[int] = []
    for w in range(weeks):
        t0 = (start + timedelta(weeks=w)).astimezone(UTC)
        out += [int((t0 + timedelta(hours=4 * k)).timestamp() * 1000) for k in range(30)]
    return np.array(out, dtype=np.int64)


def seasonal_ranges(
    n_weeks: int, seed: int = 1, smooth: bool = False
) -> tuple[np.ndarray, np.ndarray]:
    t = grid(n_weeks)
    rng = np.random.default_rng(seed)
    x = np.arange(30) / 30
    if smooth:  # within the reach of 4 sine/cosine pairs
        pat = 1.6 + 0.5 * np.sin(2 * np.pi * 2 * x) + 0.3 * np.cos(2 * np.pi * 4 * x)
    else:  # sharp daily spike (5th weekly harmonic): the shortest-half estimator must follow it
        pat = 1 + 0.8 * np.sin(x * 2 * np.pi * 3) ** 2 + (np.arange(30) % 6 == 4) * 1.5
    r = 100.0 * np.tile(pat, n_weeks) * np.exp(rng.normal(0, 0.15, len(t)))
    return t, r


# ----------------------------------------------------------------------------------------------- seasonality


def test_deseasonalise_flattens_the_weekly_pattern() -> None:
    t, r = seasonal_ranges(70)
    rt, diag = se.deseasonalise(t, r)
    ok = np.isfinite(rt)
    assert (
        ok.sum() > 0.4 * len(t) and not ok[:100].any()
    )  # warm-up: 150 trading days of history first
    b = np.tile(np.arange(30), 70)

    def spread(x: np.ndarray) -> float:
        m = np.array([x[ok & (b == k)].mean() for k in range(30)])
        return float(m.std() / m.mean())

    assert spread(rt) < 0.5 * spread(
        r
    )  # the shortest-half length is a noisy estimator at n = 30 (see the spec limitations)
    assert (
        diag.fallback_share < 0.05
    )  # 150 days = 30 observations per bin; only the first week (sigma_day warm-up) falls back


def test_deseasonalise_fff_also_flattens() -> None:
    t, r = seasonal_ranges(70, smooth=True)
    rt, _ = se.deseasonalise(t, r, method="fff")
    ok = np.isfinite(rt)
    b = np.tile(np.arange(30), 70)
    m = np.array([rt[ok & (b == k)].mean() for k in range(30)])
    raw = np.array([r[ok & (b == k)].mean() for k in range(30)])
    assert m.std() / m.mean() < 0.3 * raw.std() / raw.mean()


def test_deseasonalise_has_no_lookahead() -> None:
    t, r = seasonal_ranges(70)
    base, _ = se.deseasonalise(t, r)
    i = 1500
    r2 = r.copy()
    r2[i] *= 50  # a huge bar at index i
    alt, _ = se.deseasonalise(t, r2)
    week_end = (i // 30 + 1) * 30
    same = np.isfinite(base[:week_end]) & (np.arange(week_end) != i)
    assert np.array_equal(
        base[:week_end][same], alt[:week_end][same]
    )  # nothing up to the end of that week reacts, except bar i itself
    assert alt[i] > 20 * base[i]  # bar i is divided by the OLD factor, so it shows the spike
    r3 = r.copy()
    r3[i + 1 :] *= 3
    assert np.array_equal(
        np.nan_to_num(se.deseasonalise(t, r3)[0][: i + 1]), np.nan_to_num(base[: i + 1])
    )


def test_deseasonalise_rejects_bad_input() -> None:
    t, r = seasonal_ranges(2)
    with pytest.raises(ValueError):
        se.deseasonalise(t, r[:-1])
    with pytest.raises(ValueError):
        se.deseasonalise(t, r, method="x")
    with pytest.raises(ValueError):
        se.deseasonalise(t[::-1].copy(), r)


def test_thin_bin_fallback_is_counted() -> None:
    t, r = seasonal_ranges(70)
    _, diag = se.deseasonalise(
        t, r, window_days=60
    )  # 12 observations per bin: every bin is thin (the reason for AMENDMENT-1)
    assert diag.fallback_share == 1.0


# ----------------------------------------------------------------------------------------------- signals


def make_bars(n_weeks: int = 3) -> tuple[np.ndarray, ...]:
    t = grid(n_weeks)
    n = len(t)
    o = np.full(n, 100_000, dtype=np.int64)
    h = o + 100
    low = o - 100
    c = o.copy()
    return t, h, low, c, np.full(n, 1.0)


def test_compression_ratio_and_warmup() -> None:
    rt = np.concatenate([np.full(15, 2.0), np.full(5, 1.0)])
    c = sg.compression_ratio(rt)
    assert np.isnan(c[:19]).all()
    assert c[19] == pytest.approx(1.0 / ((15 * 2 + 5) / 20))
    assert np.isnan(sg.compression_ratio(np.r_[np.nan, np.ones(30)])[:20]).all()


def test_breakout_long_plan_and_levels() -> None:
    t, h, low, c, ratio = make_bars()
    ratio[20:23] = 0.5  # compression on bars 20..22, bar 23 is the first with C > q
    c[23] = 100_400  # closes above box high 100_100 + buffer 50
    plans, log = sg.plans(t, h, low, c, ratio, buffer=50)
    assert plans == [sg.Plan(23, 24, 1, 100_100, 99_900, 99_850)]
    assert log.episodes == [(20, 22, 23, "TRADE", "TRADE")]
    assert sg.target_price(100_450, 99_850, 1, "tp1R") == 101_050
    assert sg.target_price(100_450, 99_850, 1, "time") is None


def test_breakout_short_and_no_break() -> None:
    t, h, low, c, ratio = make_bars()
    ratio[20:23] = 0.5
    c[23] = 99_500
    p, _ = sg.plans(t, h, low, c, ratio, buffer=50)
    assert p == [sg.Plan(23, 24, -1, 100_100, 99_900, 100_150)]
    c[23] = 100_120  # above the box high but inside high + buffer
    p, log = sg.plans(t, h, low, c, ratio, buffer=50)
    assert p == [] and log.episodes[0][4] == "NO_BREAK"


def test_gap_cuts_episode_and_signal_bar_never_enters_itself() -> None:
    t, h, low, c, ratio = make_bars()
    ratio[26:30] = (
        0.5  # bars 26..29 are Thursday-Friday; bar 29 is the last of week 1, bar 30 starts the next week (gap)
    )
    c[30] = 105_000
    p, log = sg.plans(t, h, low, c, ratio, buffer=50)
    assert p == [] and log.episodes[0][3:] == ("NO_TRADE", "GAP_CUT")
    ratio[:] = 1.0
    ratio[20:23] = 0.5
    c[23] = 105_000
    p, _ = sg.plans(t, h, low, c, ratio, buffer=50)
    assert p[0].entry_bar == p[0].signal_bar + 1


def test_plans_have_no_lookahead() -> None:
    t, h, low, c, ratio = make_bars()
    ratio[20:23] = 0.5
    c[23] = 100_400
    base, _ = sg.plans(t, h, low, c, ratio, buffer=50)
    h2, l2, c2 = h.copy(), low.copy(), c.copy()
    h2[24:], l2[24:], c2[24:] = (
        h[24:] + 9_000,
        low[24:] - 9_000,
        c[24:] + 7_000,
    )  # change everything after the signal bar
    again, _ = sg.plans(t, h2, l2, c2, ratio, buffer=50)
    assert again == base


def test_plans_validate_inputs() -> None:
    t, h, low, c, ratio = make_bars()
    with pytest.raises(ValueError):
        sg.plans(t, h, low, c, ratio[:-1], buffer=1)
    with pytest.raises(ValueError):
        sg.plans(t, h, low, c, ratio, buffer=-1)


# ----------------------------------------------------------------------------------------------- overlap and tests A1-A4


def test_session_buckets() -> None:
    def ms(y: int, m: int, d: int, hh: int) -> int:
        return int(datetime(y, m, d, hh, tzinfo=NY).timestamp() * 1000)

    assert ov.session_bucket(ms(2017, 1, 1, 17)) == "weekend_edge"  # Sunday 17:00 NY
    assert ov.session_bucket(ms(2017, 1, 2, 17)) == "late"
    assert ov.session_bucket(ms(2017, 1, 2, 21)) == "asia"
    assert ov.session_bucket(ms(2017, 1, 3, 1)) == "asia"
    assert ov.session_bucket(ms(2017, 1, 3, 5)) == "london"
    assert ov.session_bucket(ms(2017, 1, 3, 9)) == "overlap"
    assert ov.session_bucket(ms(2017, 1, 3, 13)) == "ny_afternoon"


def test_a_tests_pass_on_uniform_and_fail_on_tilted_episodes() -> None:
    t = grid(40)
    assert ov.a1_session(t[::7], t)["pass"] is not None
    uni = np.arange(30)
    tilt = np.concatenate(
        [np.arange(30)] + [np.array([0, 1, 2, 3, 4, 5])] * 40
    )  # first-day slots dominate
    bins = np.tile(np.arange(30), 40)
    assert ov.a2_cramers_v(np.tile(uni, 40)[::7], bins, 30)["pass"]
    assert not ov.a2_cramers_v(tilt, bins, 30)["pass"]
    wd = np.repeat(np.arange(5), 6)
    assert ov.a3_weekday(np.tile(wd, 40)[::2], np.tile(wd, 40))["pass"]
    assert not ov.a3_weekday(np.zeros(100, dtype=int), np.tile(wd, 40))["pass"]
    assert ov.a_verdict({"pass": True}, {"pass": True}, {"pass": False}) == "FAIL"


def test_a4_news_share_excludes_above_20_percent() -> None:
    ev = np.array([1_000_000], dtype=np.int64)
    trig = np.array(
        [1_000_000 + 5 * 60_000, 9_000_000, 9_100_000, 9_200_000, 9_300_000], dtype=np.int64
    )  # 1 of 5 = 20 %: not above
    assert ov.a4_news_share(trig, ev)["exclude"] is False
    trig2 = np.array([1_000_000, 1_060_000, 9_000_000], dtype=np.int64)
    assert ov.a4_news_share(trig2, ev) == {"share": pytest.approx(2 / 3), "exclude": True}


def test_overlap_verdicts_follow_the_frozen_thresholds() -> None:
    a = [("d1", 1, 100), ("d2", 1, 100), ("d3", -1, 100), ("d4", 1, 100)]
    b = [("d1", 1, 100 + 30 * 60_000), ("d2", -1, 100), ("d9", 1, 100)]
    m = ov.overlap_metrics(a, b, [8, 8, 9, 15])
    assert m["J"] == pytest.approx(1 / 6)  # 1 same-side match, union 4 + 3 - 1
    assert m["O4"] == pytest.approx(0.5)  # d1 same side, d2 opposite
    assert m["O5"] == pytest.approx(0.75)
    assert ov.overlap_verdict(m) == "PARTIAL"  # O5 >= 0.5
    assert ov.overlap_verdict({"J": 0.5, "p_f1_given_f6": 0.0, "O4": 0.0, "O5": 0.0}) == "REDUNDANT"
    assert ov.overlap_verdict({"J": 0.1, "p_f1_given_f6": 0.6, "O4": 0.8, "O5": 0.0}) == "REDUNDANT"
    assert ov.overlap_verdict({"J": 0.1, "p_f1_given_f6": 0.6, "O4": 0.79, "O5": 0.1}) == "DISTINCT"


# ----------------------------------------------------------------------------------------------- sizing, walk-forward, registry

EUR = sz.SymbolSpec(digits=5, contract_size=100_000)
XAU = sz.SymbolSpec(digits=2, contract_size=100)


def test_small_account_is_flagged_not_rejected() -> None:
    s = sz.size_trade(50.0, 0.01, 400, 20, 1.10, EUR)  # 40-pip stop: 0.01 lot loses $4 = 8 % of $50
    assert s.skipped is None and s.lots == 0.01 and "MINLOT_OVER_RISK" in s.flags
    big = sz.size_trade(10_000.0, 0.01, 400, 20, 1.10, EUR)
    assert big.lots == 0.25 and big.flags == ()
    assert sz.size_trade(100.0, 0.01, 0, 0, 1.1, EUR).skipped == "SKIPPED_SIZE"


def test_cost_and_margin_flags() -> None:
    s = sz.size_trade(
        10_000.0, 0.01, 100, 20, 1.10, EUR
    )  # cost 20 of a 100-point stop = 20 % > 15 %
    assert "COST_OVER_RISK" in s.flags
    g = sz.size_trade(
        50.0, 0.01, 2000, 30, 2000.0, XAU
    )  # 0.01 lot of gold: margin 0.01*100*2000/100 = $20 = 40 %, loss $20
    assert "MINLOT_OVER_RISK" in g.flags and "MARGIN_OVER_50" not in g.flags
    with pytest.raises(ValueError):
        sz.size_trade(50.0, 0.05, 100, 1, 1.0, EUR)


def test_walk_forward_folds() -> None:
    f = wf.folds()
    assert len(f) == 15
    assert (f[0].train_first, f[0].train_last, f[0].test_first, f[0].test_last) == (
        "2017-04",
        "2019-03",
        "2019-04",
        "2019-09",
    )
    assert (
        f[-1].test_first == "2026-04" and f[-1].test_last == "2026-10"
    )  # the leftover month joins the last test window
    for a, b in itertools.pairwise(f):
        assert (
            b.train_first > a.train_first and b.test_first > a.test_last
        )  # rolling, tests never overlap


def test_select_variant_rules() -> None:
    assert wf.select_variant({"tp1R": (30, 0.10), "time": (30, 0.20)}) == "time"
    assert wf.select_variant({"tp1R": (30, 0.20), "time": (30, 0.20)}) == "tp1R"
    assert (
        wf.select_variant({"tp1R": (10, 0.0), "time": (30, 0.9)}) == "tp1R"
    )  # too few trades: default, no fitting on noise


def test_demo_gate_and_veto() -> None:
    ok = wf.demo_gate(1.1, 100, 0.90, 1.0, 0.20)
    assert ok["ok"] is True
    bad = wf.demo_gate(1.09, 500, 0.99, 50.0, 0.05)
    assert bad["ok"] is False and bad["veto"] is True
    assert wf.demo_gate(float("nan"), 500, 0.99, 1.0, 0.1)["veto"] is True
    assert wf.demo_gate(1.5, 99, 0.99, 1.0, 0.1)["ok"] is False
    assert wf.demo_gate(1.5, 500, 0.99, 0.0, 0.1)["checks"]["cost_x1.25_profitable"] is False


def test_registry_fragment() -> None:
    r = tr.build()
    ids = [x["id"] for x in r["trials"]]
    assert len(ids) == len(set(ids)) == 9 == r["f6_trials"]
    assert sum(x["status"] == "DRAFT" for x in r["trials"]) == 6
    assert r == tr.build()  # deterministic, hashes included
    assert r["dsr_n_prior"] == 141 and r["windows"]["walk_forward"]["folds"] == 15
    hashes = [x["param_hash"] for x in r["trials"] if "param_hash" in x]
    assert len(set(hashes)) == 6


def test_view_b_drops_trades_over_3_percent() -> None:
    a = sz.size_trade(50.0, 0.01, 100, 1, 1.10, EUR)  # 0.01 lot x 100 points = $1 = 2 %
    b = sz.size_trade(50.0, 0.01, 400, 1, 1.10, EUR)  # $4 = 8 %
    assert sz.keep_in_view_b(a, 50.0) and not sz.keep_in_view_b(b, 50.0)
    assert not sz.keep_in_view_b(sz.size_trade(50.0, 0.01, 0, 0, 1.1, EUR), 50.0)


def test_deseasonalise_refuses_bars_outside_the_fx_week() -> None:
    t = np.array(
        [int(datetime(2017, 7, 8, 12, tzinfo=UTC).timestamp() * 1000)], dtype=np.int64
    )  # a Saturday noon
    with pytest.raises(ValueError):
        se.deseasonalise(t, np.array([1.0]))
