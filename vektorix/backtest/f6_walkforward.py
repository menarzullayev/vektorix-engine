"""F6 walk-forward folds, per-fold variant selection and the demo gate (owner decisions 2026-12-30). No data, no P/L inside.

Folds are rolling: ``TRAIN_M`` months of training, ``TEST_M`` months of out-of-sample test, step ``TEST_M``; the first training
month is the first trading month (2017-04). The last fold's test absorbs the months left over (a short tail is never a fold).
Nothing is fitted except the choice between the two exit variants of one instrument, taken on the training months only.

The demo gate is the owner's: walk-forward PF >= 1.1, >= 100 out-of-sample trades, DSR >= 0.90, positive net result with every
cost x 1.25, max MARK-TO-MARKET drawdown <= 20 % (the closed-trade drawdown is reported beside it). A trial that fails walk-forward is rejected (veto), whatever its net profit.
"""

from __future__ import annotations

from dataclasses import dataclass

FIRST_TRADE_MONTH, LAST_MONTH = "2017-04", "2026-10"
TRAIN_M, TEST_M = 24, 6
SELECT_MIN_TRADES = 20
DEFAULT_VARIANT = "tp1R"
GATE = {"wf_pf_min": 1.1, "trades_min": 100, "dsr_min": 0.90, "cost_mult": 1.25, "max_dd": 0.20}


def _idx(m: str) -> int:
    y, mo = m.split("-")
    return int(y) * 12 + int(mo) - 1


def _month(i: int) -> str:
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


@dataclass(frozen=True)
class Fold:
    train_first: str
    train_last: str
    test_first: str
    test_last: str


def folds(
    first: str = FIRST_TRADE_MONTH,
    last: str = LAST_MONTH,
    train_m: int = TRAIN_M,
    test_m: int = TEST_M,
) -> list[Fold]:
    a, z = _idx(first), _idx(last)
    out: list[Fold] = []
    t0 = a + train_m
    while t0 + test_m - 1 <= z:
        out.append(Fold(_month(t0 - train_m), _month(t0 - 1), _month(t0), _month(t0 + test_m - 1)))
        t0 += test_m
    if out and _idx(out[-1].test_last) < z:  # leftover months join the last test window
        f = out[-1]
        out[-1] = Fold(f.train_first, f.train_last, f.test_first, _month(z))
    return out


def select_variant(train: dict[str, tuple[int, float]]) -> str:
    """Pick the variant with the higher net expectancy (R) on the training months; ``train[v] = (trades, expectancy_R)``.

    Fewer than ``SELECT_MIN_TRADES`` trades for any variant, or a tie, -> ``DEFAULT_VARIANT`` (no fitting on noise).
    """
    if any(n < SELECT_MIN_TRADES for n, _ in train.values()):
        return DEFAULT_VARIANT
    best = max(e for _, e in train.values())
    winners = [v for v, (_, e) in train.items() if e == best]
    return DEFAULT_VARIANT if DEFAULT_VARIANT in winners or len(winners) != 1 else winners[0]


def demo_gate(
    wf_pf: float, trades: int, dsr: float, net_at_cost_x125: float, max_dd: float
) -> dict[str, object]:
    """Mechanical verdict: every condition listed, ``ok`` only when all hold. NaN fails."""
    checks = {
        "wf_pf": wf_pf >= GATE["wf_pf_min"],
        "trades": trades >= GATE["trades_min"],
        "dsr": dsr >= GATE["dsr_min"],
        "cost_x1.25_profitable": net_at_cost_x125 > 0,
        "max_dd": max_dd <= GATE["max_dd"],
    }
    return {"ok": all(checks.values()), "checks": checks, "veto": not checks["wf_pf"]}
