"""Evaluation of the wave-2 result files of ``scripts/family_trial_run.py --mode full`` (gates G0..G9, SPA, PBO, DSR).

  is_evaluate_v2.py evaluate --root RESULTS_ROOT --registry TRIAL_REGISTRY_v3.json --out OUT_DIR
                    [--n-boot 10000] [--seed-salt SALT] [--n-trials N] [--require-final-m] [--pin NAME=VALUE ...] [--allow-incomplete] [--expect-window is]
                    [--preset s2_w1_g90|legacy] [--rates policy_rates.csv] [--g9-scope gate_views|acceptance]
                    [--accept-cost C] [--accept-swap S] [--accept-gap G] [--g3-cost C]   (override single parts of the preset)

It reads no tick data: the equity file of every run carries the day-end quotes. It writes ``OUT_DIR/evaluation.json``
(canonical, with the SHA-256 of the code files, the registry and every input file) and ``OUT_DIR/evaluation.md``. The view
default is the pre-registered Cost Model v2 view S2 (SS06A) + W1 + G90 (G3: SS06B + W1 + G90; G6: the same under P2; P3: the same under
P3). ``--preset legacy`` (SS06A + SWAPCUR + GH) is a diagnostic. A W1 result needs ``--rates``: the table is hash-checked.
An incomplete result set is refused unless ``--allow-incomplete`` is given; the report then starts with INCOMPLETE.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from vektorix.backtest import evaluation as ev
from vektorix.backtest import evaluation_v2 as e2


def cmd_evaluate(a: argparse.Namespace) -> int:
    cost, swap, gap, g3 = e2.VIEW_PRESETS[a.preset]
    params = e2.ParamsV2(n_boot=a.n_boot, seed_salt=a.seed_salt, expect_window=a.expect_window, engine=a.engine, trade_from=a.trade_from,
                         allow_incomplete=a.allow_incomplete, n_trials=a.n_trials, accept_cost=a.accept_cost or cost,
                         accept_swap=a.accept_swap or swap, accept_gap=a.accept_gap or gap, g3_cost=a.g3_cost or g3, rates_path=a.rates,
                         g9_scope=a.g9_scope, require_runner_state=not a.no_runner_state, require_final_m=a.require_final_m,
                         expect=dict(x.split("=", 1) for x in (a.pin or [])))
    try:
        result = e2.evaluate(Path(a.root), Path(a.registry), params)
    except ev.IncompleteResultSet as exc:
        print(f"REFUSED: {exc} (use --allow-incomplete to evaluate anyway)")
        return 2
    except ValueError as exc:  # e.g. a DSR N below the number of registered trials
        print(f"REFUSED: {exc}")
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_bytes(e2.canonical_json(result).encode("utf-8"))
    (out / "evaluation.md").write_bytes(e2.render_markdown(result).encode("utf-8"))
    jobs = result["jobs"]
    print(f"jobs={len(jobs)} usable={sum(1 for j in jobs.values() if j['usable'])} incomplete={result['incomplete']} -> {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("evaluate")
    for name in ("root", "registry", "out"):
        e.add_argument(f"--{name}", required=True)
    e.add_argument("--n-boot", type=int, default=ev.N_BOOT_DEFAULT)
    e.add_argument("--seed-salt", default="")
    e.add_argument("--n-trials", type=int, default=None, help="DSR N; default: dsr_n_total of the registry; fewer than the registered trials is an error")
    e.add_argument("--allow-incomplete", action="store_true")
    e.add_argument("--expect-window", default="is")
    e.add_argument("--trade-from", default=None)
    e.add_argument("--engine", default="reference")
    e.add_argument("--preset", default=e2.DEFAULT_PRESET, choices=sorted(e2.VIEW_PRESETS),
                   help="s2_w1_g90 = pre-registered acceptance view; legacy = first-wave view, diagnostic only")
    e.add_argument("--rates", default=None, help="policy_rates.csv used by the W1 runs (hash-checked against the result files)")
    e.add_argument("--accept-cost", default=None)
    e.add_argument("--accept-swap", default=None)
    e.add_argument("--accept-gap", default=None)
    e.add_argument("--g3-cost", default=None)
    e.add_argument("--g9-scope", default="gate_views", choices=e2.G9_SCOPES,
                   help="gate_views = preregistered (acceptance, G3 view, P2; P3 excluded); acceptance = diagnostic only")
    e.add_argument("--require-final-m", action="store_true", help="the m file of every W1 result must be status FINAL (set it for the prereg run)")
    e.add_argument("--pin", action="append", default=None,
                   help="NAME=VALUE the whole wave must carry (catalog_sha256, rates_sha256, m_sha256, dataset_manifest_sha256, git_commit, ...)")
    e.add_argument("--no-runner-state", action="store_true", help="do not require _runner/state/<job>.json (not for the IS wave)")
    a = ap.parse_args(argv)
    return cmd_evaluate(a)


if __name__ == "__main__":
    raise SystemExit(main())
