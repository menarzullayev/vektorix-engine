"""Write the job list of the confirmation stage (PERMUTATION_PROTOCOL.md section 10.10). Deterministic; no results used.

Usage: python -I make_confirm_jobs.py OUT_DIR_ON_HOST JOBS.json
"""

from __future__ import annotations

import json
import sys

BLOCKS = "M15,H1,H4,D1"  # selected by the pre-stated rule on the full screening study
PERMS = 999
NULLS = ("null_iid", "null_garch")
ALPHAS = ("short_alpha", "trend_alpha", "donchian_alpha")


def main() -> None:
    out_dir, jobs_file = sys.argv[1].rstrip("/"), sys.argv[2]
    plan = []  # (world, weeks, corr, total datasets, datasets per job)
    for w in NULLS:
        plan += [(w, 247, "none", 100, 5), (w, 104, "none", 100, 10)]
    for w in ALPHAS:
        plan += [(w, 247, "none", 60, 5), (w, 104, "none", 60, 10)]
    for corr in ("indep", "joint"):
        plan += [(w, 104, corr, 100, 10) for w in NULLS] + [("trend_alpha", 104, corr, 60, 10)]
    jobs, seed = [], 301
    for world, weeks, corr, total, per in plan:
        for part in range(total // per):
            jobs.append({"out": f"{out_dir}/{world}_{weeks}w_{corr}_p{part:02d}.json", "world": world, "weeks": weeks, "datasets": per,
                         "perms": PERMS, "seed": seed, "blocks": BLOCKS, "corr": corr})
            seed += 1
    jobs.sort(key=lambda j: -j["weeks"])  # long jobs first
    with open(jobs_file, "w", encoding="utf-8") as fh:
        json.dump(jobs, fh, indent=0)
    print(len(jobs), "jobs, seeds 301 ..", seed - 1, "| datasets", sum(j["datasets"] for j in jobs))


if __name__ == "__main__":
    main()
