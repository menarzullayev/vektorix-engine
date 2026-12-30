"""``Spec.margin_covers_stop`` (audit F-4): with the switch on no position can fall under its margin before its own stop."""

from __future__ import annotations

import dataclasses
from importlib import import_module
from typing import Any

import pytest

pytest.importorskip("nautilus_trader")

VARIANT = {"f1": 1, "f2": 0.5, "f3": 1.0, "f4": 10}
#: per family a thin book on which the old rule lets positions fall under their margin: (random-walk step, leverage, balance)
THIN = {"f1": (8, 10.0, 1000.0), "f2": (5, 50.0, 1000.0), "f3": (2, 100.0, 1000.0), "f4": (1, 50.0, 1000.0)}


def runs(family: str, seed: int, step: int = 20, **spec_kw: Any) -> tuple[Any, Any]:
    ref = import_module(f"vektorix.backtest.{family}_reference")
    nau = import_module(f"vektorix.backtest.{family}_nautilus")
    fx = import_module(f"tests.fixtures.{family}_scenarios")
    spec = dataclasses.replace(fx.EUR, **spec_kw)
    if family == "f4":
        object.__setattr__(spec, "symbol", fx.EUR.symbol)
    sc = fx.random_walk(seed, spec=spec, step=step)
    args = (sc.ts, sc.bid, sc.ask, sc.windows, spec, ref.Variant.of(VARIANT[family]))
    return ref.run(*args), nau.run(*args)


def kinds(log: Any) -> list[str]:
    return [e[7] if e[2] == "SKIP" else e[2] for e in log.events]


@pytest.mark.parametrize("family", ["f1", "f2", "f3", "f4"])
def test_the_switch_replaces_alerts_by_rejections_in_both_engines(family: str) -> None:
    step, leverage, balance = THIN[family]
    thin: dict[str, Any] = {"start_balance": balance, "leverage": leverage, "risk": 0.03, "cost_mult": 0}
    assert "RISK_ALERT" in kinds(runs(family, 1, step, **thin)[0]), "the scenario must show the defect with the switch off"
    ref, nau = runs(family, 1, step, margin_covers_stop=True, **thin)
    assert "RISK_ALERT" not in kinds(ref) and "SKIPPED_MARGIN" in kinds(ref) and "ENTRY" in kinds(ref)
    assert [tuple(e) for e in ref.events] == [tuple(e) for e in nau.events]


@pytest.mark.parametrize("family", ["f1", "f2", "f3", "f4"])
def test_the_switch_changes_nothing_on_a_normal_book(family: str) -> None:
    assert runs(family, 5)[0].events == runs(family, 5, margin_covers_stop=True)[0].events
