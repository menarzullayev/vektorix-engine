"""A variant must get the same fills in a shared replay as in a replay of its own (scripted orders, not strategies)."""

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from vektorix.backtest import multi_replay as mr


def synthetic(n: int = 20_000, seed: int = 7) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    ts = 1_600_000_000_000 + np.cumsum(rng.integers(1, 400, n)).astype(np.int64)
    mid = 110_000 + np.cumsum(rng.integers(-6, 7, n)).astype(np.int64)
    spread = rng.choice([6, 7, 8, 12], n).astype(np.int64)
    return ts, mid - spread // 2, mid - spread // 2 + spread


def test_combined_replay_gives_every_variant_its_solo_fills() -> None:
    ts, bid, ask = synthetic()
    variants = mr.make_variants(bid, ask, 6)
    solo, _ = mr.run_solo(ts, bid, ask, 5, variants)
    combined, _ = mr.run_combined(ts, bid, ask, 5, variants)
    assert sorted(solo) == sorted(combined) == list(range(6))
    for v in range(6):
        assert solo[v], f"variant {v} produced no fills - the check would be empty"
        assert combined[v] == solo[v], f"variant {v} differs between the shared and the solo replay"
    assert mr.fills_digest(solo) == mr.fills_digest(combined)


def test_every_entry_is_closed_by_its_own_exit() -> None:
    ts, bid, ask = synthetic()
    variants = mr.make_variants(bid, ask, 4)
    combined, _ = mr.run_combined(ts, bid, ask, 5, variants)
    for v, fills in combined.items():
        entries = [f for f in fills if f[0] == "ENTRY"]
        exits = [f for f in fills if f[0] in ("SL", "TP")]
        assert len(entries) == len(variants[v])
        assert len(exits) <= len(entries)
        assert all(f[3] == 10_000.0 for f in fills), "a fill size other than the scripted 0.10 lot means positions were mixed"


def test_removing_a_variant_does_not_change_the_others() -> None:
    ts, bid, ask = synthetic()
    variants = mr.make_variants(bid, ask, 5)
    full, _ = mr.run_combined(ts, bid, ask, 5, variants)
    part, _ = mr.replay_fills(ts, bid, ask, 5, {v: variants[v] for v in (0, 2, 4)})
    for v in (0, 2, 4):
        assert part[v] == full[v]


def test_digest_detects_a_changed_fill() -> None:
    ts, bid, ask = synthetic(5_000)
    variants = mr.make_variants(bid, ask, 2)
    fills, _ = mr.run_combined(ts, bid, ask, 5, variants)
    changed = {k: list(v) for k, v in fills.items()}
    role, t, px, qty = changed[0][0]
    changed[0][0] = (role, t, px + 1, qty)
    assert mr.fills_digest(changed) != mr.fills_digest(fills)


# ---- financial independence: private ledgers on a shared account -------------------------------------------------

def _ledger_runs(count: int = 5) -> tuple[tuple[np.ndarray, np.ndarray, np.ndarray], list[list[mr.ScriptedOrder]], dict[int, mr.Ledger]]:
    ts, bid, ask = synthetic()
    variants = mr.make_variants(bid, ask, count)
    ledgers = {v: mr.Ledger(start_equity=10_000.0 + 2_500.0 * v, risk_fraction=0.01 + 0.005 * v) for v in range(count)}
    return (ts, bid, ask), variants, ledgers


def test_private_ledger_gives_the_same_sizes_and_equity_alone_and_together() -> None:
    (ts, bid, ask), variants, ledgers = _ledger_runs()
    together, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), ledgers)
    for v in range(len(variants)):
        alone, _ = mr.replay_detailed(ts, bid, ask, 5, {v: variants[v]}, {v: ledgers[v]})
        assert alone[v].fills, f"variant {v} produced no fills"
        assert together[v].fills == alone[v].fills, f"variant {v}: fills or order sizes differ"
        assert together[v].equity_curve == alone[v].equity_curve, f"variant {v}: equity curve differs"
        assert together[v].final_equity == alone[v].final_equity
        assert together[v].rejected == 0 and alone[v].rejected == 0


def test_sizes_come_from_the_private_equity_not_from_the_scripted_lot() -> None:
    (ts, bid, ask), variants, ledgers = _ledger_runs(3)
    res, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), ledgers)
    sizes = {v: {f[3] for f in r.fills if f[0] == "ENTRY"} for v, r in res.items()}
    assert sizes[0] != sizes[2], "variants with different equity and risk must not trade identical sizes"
    assert all(q % mr.LOT_STEP_UNITS == 0 for s in sizes.values() for q in s)


def test_a_ruinous_variant_does_not_touch_the_others() -> None:
    (ts, bid, ask), variants, ledgers = _ledger_runs()
    clean, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), ledgers)
    # the same schedule as variant 0, but with twenty times the equity and twice the risk: about 80 lots per order
    poisoned_variants = {**dict(enumerate(variants)), 99: variants[0]}
    poisoned_ledgers = {**ledgers, 99: mr.Ledger(start_equity=200_000.0, risk_fraction=0.02, leverage=1_000_000.0)}
    dirty, _ = mr.replay_detailed(ts, bid, ask, 5, poisoned_variants, poisoned_ledgers)
    assert dirty[99].fills, "the ruinous variant must actually trade for this test to mean anything"
    assert abs(dirty[99].final_equity - 200_000.0) > 1_000.0, "its private equity must really move"
    for v in range(len(variants)):
        assert dirty[v].fills == clean[v].fills
        assert dirty[v].equity_curve == clean[v].equity_curve
        assert dirty[v].rejected == 0


def test_private_margin_limit_makes_a_variant_skip_its_own_order() -> None:
    (ts, bid, ask), variants, _ = _ledger_runs(2)
    tight = {0: mr.Ledger(start_equity=10_000.0, risk_fraction=0.01, leverage=0.5), 1: mr.Ledger()}
    res, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), tight)
    assert res[0].skipped > 0, "with leverage 0.5 the private margin check must refuse orders"
    assert res[0].skipped_margin == res[0].skipped, "every skip here is a margin skip, and it must be counted as one"
    assert res[1].skipped == 0 and res[1].skipped_margin == 0 and res[1].fills


def test_shared_account_size_does_not_change_any_variant() -> None:
    """Measured on Nautilus 1.231 with this venue configuration: the engine fills orders of 60-70 lots on a shared
    margin account of 1 000 USD without rejecting or denying them. So the shared account never binds here - and
    it is NOT a margin model either. Margin and stop-out must come from the private ledger."""
    (ts, bid, ask), variants, _ = _ledger_runs(3)
    big = {v: mr.Ledger(start_equity=200_000.0, risk_fraction=0.02, leverage=1_000_000.0) for v in range(3)}
    tiny, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), big, account_usd=1_000)
    huge, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), big, account_usd=100_000_000)
    for v in range(3):
        assert tiny[v].fills and tiny[v].fills == huge[v].fills
        assert tiny[v].equity_curve == huge[v].equity_curve
        assert tiny[v].rejected == 0 and huge[v].rejected == 0
        assert max(f[3] for f in tiny[v].fills) > 5_000_000, "the orders must be far beyond what 1 000 USD could carry"



# ---- margin level and stop-out in the private ledger (specification SS-37) -----------------------------------------

def falling(n: int = 3_000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One point down per tick, constant spread of 8 points: a long position only loses."""
    ts = 1_600_000_000_000 + 100 * np.arange(n, dtype=np.int64)
    bid = 110_000 - np.arange(n, dtype=np.int64)
    return ts, bid, bid + 8


def test_margin_level_is_reported_and_stays_positive_for_an_ordinary_variant() -> None:
    (ts, bid, ask), variants, ledgers = _ledger_runs(2)
    res, _ = mr.replay_detailed(ts, bid, ask, 5, dict(enumerate(variants)), ledgers)
    for v in range(2):
        assert res[v].min_margin_level is not None and res[v].min_margin_level > 100.0
        assert not res[v].stopped_out


def test_stop_out_closes_the_position_before_its_stop_loss_and_blocks_later_orders() -> None:
    ts, bid, ask = falling()
    # risk 200% of equity over a 1 000-point stop: the equity is gone after about 500 points, long before the stop
    orders = [mr.ScriptedOrder(10, "BUY", 0.10, int(ask[10]) - 1_000, int(ask[10]) + 1_000),
              mr.ScriptedOrder(2_000, "BUY", 0.10, int(ask[2_000]) - 1_000, int(ask[2_000]) + 1_000)]
    reckless = mr.Ledger(start_equity=10_000.0, risk_fraction=2.0, leverage=1_000_000.0)
    res, _ = mr.replay_detailed(ts, bid, ask, 5, {0: orders}, {0: reckless})
    roles = [f[0] for f in res[0].fills]
    assert roles == ["ENTRY", "STOP_OUT"], roles
    assert res[0].stopped_out
    assert res[0].min_margin_level is not None and res[0].min_margin_level <= 0.0
    entry_px, out_px = res[0].fills[0][2], res[0].fills[1][2]
    assert 480 <= entry_px - out_px <= 520, "the close must come where the equity is exhausted, not at the 1 000-point stop"
    assert abs(res[0].final_equity) < 200.0, "what is left must be near zero"


def test_a_stopped_out_variant_does_not_change_its_neighbours() -> None:
    ts, bid, ask = falling()
    calm = [mr.ScriptedOrder(50, "SELL", 0.10, int(bid[50]) + 300, int(bid[50]) - 300)]
    wild = [mr.ScriptedOrder(10, "BUY", 0.10, int(ask[10]) - 1_000, int(ask[10]) + 1_000)]
    alone, _ = mr.replay_detailed(ts, bid, ask, 5, {0: calm}, {0: mr.Ledger()})
    both, _ = mr.replay_detailed(ts, bid, ask, 5, {0: calm, 1: wild},
                                 {0: mr.Ledger(), 1: mr.Ledger(risk_fraction=2.0, leverage=1_000_000.0)})
    assert both[1].stopped_out
    assert both[0].fills == alone[0].fills and both[0].equity_curve == alone[0].equity_curve
    assert not both[0].stopped_out

