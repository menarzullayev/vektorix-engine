"""Apply the PRE-STATED selection rule (PERMUTATION_PROTOCOL.md section 10.6) to the registry-composition study.

Usage: python -I permutation_registry_analyze.py RESULT_DIR [OUT.json]

Written before any result of that study existed, so that the evaluation is mechanical:
  1. screening   a configuration stays when, in both null worlds and at every available length, the rejection share
                 at alpha 0.05 does not exceed 0.05 + 2*SE, SE = sqrt(0.05*0.95/datasets);
  2. ranking     by the LOWEST power over the three alpha worlds (longest available length, alpha 0.05);
                 differences within 2*SE of the power estimate count as ties;
  3. tie-break   longer blocks first (sum of log block lengths), then the "one step below the signal timeframe" rule.
Files of the same world and length (different seeds) are pooled by stacking their p-value matrices.
Nothing is selected here for use: the chosen configuration must pass a separate confirmation run.
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import permutation_registry_sim as sim  # noqa: E402

NULLS = ("null_iid", "null_garch")
ALPHAS = ("short_alpha", "trend_alpha", "donchian_alpha")
MINUTES = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}
ONE_BELOW = ("M5", "M15", "H1", "H4")
MATCHED = ("M15", "H1", "H4", "D1")
FINEST = ("M1", "M5", "M15", "H1")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    base = Path(sys.argv[1])
    configs = list(itertools.product(*(sim.CANDS[tf] for tf in sim.TFS)))
    pooled: dict[tuple[str, int], list[np.ndarray]] = defaultdict(list)
    meta: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for f in sorted(base.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        p = np.load(f.with_suffix(".p.npy"))
        assert p.shape == (d["datasets"], len(configs)), (f.name, p.shape)
        pooled[(d["world"], d["weeks"])].append(p)
        meta[(d["world"], d["weeks"])].append({"file": f.name, "seed": d["seed"], "datasets": d["datasets"], "permutations": d["permutations"],
                                               "p_values_sha256": d["p_values_sha256"], "result_sha256": d["result_sha256"]})
    if not pooled:
        print("no result files yet")
        return
    P = {k: np.vstack(v) for k, v in pooled.items()}
    lengths = sorted({w for _, w in P})
    longest = lengths[-1]
    print("available:", {f"{w}/{n}w": int(P[(w, n)].shape[0]) for w, n in sorted(P)})
    missing = [f"{w}/{n}w" for w in NULLS + ALPHAS for n in lengths if (w, n) not in P]
    if missing:
        print("MISSING (result is preliminary):", missing)

    def rate(world: str, weeks: int, ci: int, alpha: float = 0.05) -> float | None:
        return float((P[(world, weeks)][:, ci] <= alpha).mean()) if (world, weeks) in P else None

    rows = []
    for ci, cfg in enumerate(configs):
        null_ok, worst_null = True, 0.0
        for w in NULLS:
            for n in lengths:
                r = rate(w, n, ci)
                if r is None:
                    continue
                se = math.sqrt(0.05 * 0.95 / P[(w, n)].shape[0])
                worst_null = max(worst_null, r)
                null_ok &= r <= 0.05 + 2 * se
        powers = {w: rate(w, longest, ci) for w in ALPHAS}
        have = [v for v in powers.values() if v is not None]
        rows.append({"blocks": dict(zip(sim.TFS, cfg)), "cfg": cfg, "null_ok": null_ok, "worst_null": round(worst_null, 4),
                     "power": {k: (None if v is None else round(v, 4)) for k, v in powers.items()}, "min_power": round(min(have), 4) if have else None,
                     "length_score": round(sum(math.log(MINUTES[b]) for b in cfg), 3), "one_below": cfg == ONE_BELOW})
    kept = [r for r in rows if r["null_ok"] and r["min_power"] is not None]
    n_alpha = min((P[(w, longest)].shape[0] for w in ALPHAS if (w, longest) in P), default=0)
    best = max((r["min_power"] for r in kept), default=None)
    winner = None
    if best is not None and n_alpha:
        se_pow = math.sqrt(max(best * (1 - best), 1e-9) / n_alpha)
        tied = [r for r in kept if r["min_power"] >= best - 2 * se_pow]
        tied.sort(key=lambda r: (-r["length_score"], not r["one_below"]))
        winner = tied[0]
        print(f"\nscreening: {len(kept)} of {len(rows)} configurations pass the null check; best min-power {best:.3f}; "
              f"{len(tied)} within 2 SE ({2 * se_pow:.3f}) of it")
        print("selected by the pre-stated rule:", winner["blocks"], "| worst null", winner["worst_null"], "| power", winner["power"])
        print("role rule: min power", winner["min_power"], "->", "MANDATORY GATE allowed" if winner["min_power"] >= 0.5 else "DIAGNOSTIC ONLY (below 0.50)")
    print("\nnamed configurations:")
    for name, cfg in (("matched (block = signal timeframe)", MATCHED), ("one step below", ONE_BELOW), ("finest", FINEST)):
        r = next(x for x in rows if x["cfg"] == cfg)
        print(f"  {name:<36} null_ok {r['null_ok']} worst_null {r['worst_null']} power {r['power']}")
    print("\nnull rejection at alpha 0.05 by world/length for the named configurations and the selection:")
    for (w, n) in sorted(P):
        if w in NULLS:
            line = {name: round(rate(w, n, configs.index(cfg)), 3) for name, cfg in (("matched", MATCHED), ("one_below", ONE_BELOW), ("finest", FINEST))}
            if winner:
                line["selected"] = round(rate(w, n, configs.index(winner["cfg"])), 3)
            print(f"  {w} {n}w n={P[(w, n)].shape[0]}: {line}")
    print("\ntop 8 by min power among configurations that pass the null check:")
    for r in sorted(kept, key=lambda r: -r["min_power"])[:8]:
        print("  ", r["blocks"], "min_power", r["min_power"], "worst_null", r["worst_null"])
    failed = [r for r in rows if not r["null_ok"]]
    print(f"\nconfigurations failing the null check: {len(failed)}")
    by_block: dict[str, int] = defaultdict(int)
    for r in failed:
        for tf, b in r["blocks"].items():
            by_block[f"{tf}:{b}"] += 1
    print("  how often each block choice appears among them:", dict(sorted(by_block.items(), key=lambda kv: -kv[1])))
    if len(sys.argv) > 2:
        for r in rows:
            r.pop("cfg")
        Path(sys.argv[2]).write_text(json.dumps({"lengths": lengths, "inputs": {f"{w}/{n}w": m for (w, n), m in meta.items()}, "selected": winner and winner["blocks"],
                                                 "configurations": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
