"""Write a job_runner manifest that runs registered trials with scripts/trial_run.py.

  make_trial_manifest.py --registry R.json --curated DIR --catalog C.json --months 2016-01:2017-03
                         --views rehearsal|full --engine reference|nautilus --python PYTHON --script trial_run.py
                         --out MANIFEST.json [--mode rehearsal|full] [--trials ID,ID,...]

Views (COST_MODEL_SPEC section 8):
  rehearsal : one job per trial: SS06A / SWAPCUR (the acceptance view)
  full      : nine jobs per trial: {BASE, SS06A, SS06B} x {SWAP0, SWAPCUR, SWAP2X}, plus SS06A / SWAPCUR with the
              heavy gold slippage for XAUUSD trials
Output paths in the manifest are relative (job_runner refuses anything else); the absolute input paths are given
through --registry / --curated / --catalog on the machine where the manifest is generated and run.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

VIEWS = {"rehearsal": [("SS06A", "SWAPCUR")],
         "full": [(c, s) for c in ("BASE", "SS06A", "SS06B") for s in ("SWAP0", "SWAPCUR", "SWAP2X")]}


def main() -> None:
    ap = argparse.ArgumentParser()
    for name in ("registry", "curated", "catalog", "months", "views", "engine", "python", "script", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--mode", default="rehearsal", choices=("rehearsal", "full"))
    ap.add_argument("--trials", default="")
    ap.add_argument("--policies", default="P0", help="comma separated data policies, e.g. P0,P2")
    ap.add_argument("--window", default="tier_b_stress")
    ap.add_argument("--confirm-window", default=None)
    ap.add_argument("--trade-from", default=None)
    ap.add_argument("--broker-spec", default=None)
    ap.add_argument("--veto-policy", default=None, help="extra policy run only in the acceptance view SS06A / SWAPCUR (P3: veto column)")
    a = ap.parse_args()
    registry = json.loads(Path(a.registry).read_text(encoding="utf-8"))
    wanted = set(a.trials.split(",")) if a.trials else None
    jobs: list[dict[str, object]] = []
    covered: set[str] = set()
    for trial in registry["trials"]:
        if wanted is not None and trial["id"] not in wanted:
            continue
        views = [(c, s, False) for c, s in VIEWS[a.views]]
        if a.views == "full" and trial["instrument"] == "XAUUSD":
            views.append(("SS06A", "SWAPCUR", True))
        plan = [(policy, views) for policy in a.policies.split(",")]
        if a.veto_policy:
            plan.append((a.veto_policy, [("SS06A", "SWAPCUR", False)]))
        for policy, policy_views in plan:
            for cost, swap, heavy in policy_views:
                # P0 keeps the historical job name so that earlier result sets stay comparable by name
                name = f"{trial['id']}.{a.engine}.{cost}.{swap}" + (".GOLDHEAVY" if heavy else "") + ("" if policy == "P0" else f".{policy}")
                out = f"res/{name}.json"
                argv = [a.python, a.script, "--registry", a.registry, "--curated", a.curated, "--catalog", a.catalog, "--trial", trial["id"],
                        "--months", a.months, "--cost", cost, "--swap", swap, "--engine", a.engine, "--mode", a.mode, "--policy", policy,
                        "--window", a.window, "--out", "{out0}"]
                for flag, value in (("--confirm-window", a.confirm_window), ("--trade-from", a.trade_from), ("--broker-spec", a.broker_spec)):
                    if value:
                        argv += [flag, value]
                if heavy:
                    argv.append("--gold-heavy")
                jobs.append({"name": name, "argv": argv, "outputs": [out], "expect_json": True})
                covered.add(trial["id"])
    if wanted is not None and covered != wanted:
        raise SystemExit("some requested trial ids are not in the registry")
    Path(a.out).write_text(json.dumps({"jobs": jobs}, indent=1), encoding="utf-8")
    print(f"{len(jobs)} jobs for {len(covered)} trials -> {a.out}")


if __name__ == "__main__":
    main()
