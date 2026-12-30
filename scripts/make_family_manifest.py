"""Write a job_runner manifest that runs the wave-2 trials with scripts/family_trial_run.py.

  make_family_manifest.py --registry R.json --curated DIR --catalog C.json --window tierb|is --python PYTHON
                          --script family_trial_run.py --out MANIFEST.json
                          [--preset wave2|wave2_sensitivity|gates|acceptance|full | --views COST:SWAP:POLICY[:GAP],...]
                          [--rates policy_rates.csv --w1-m-file m.json] [--dataset-manifest FILE]
                          [--mode rehearsal|full] [--trials ID,ID,...] [--months FIRST:LAST] [--embed-allow-is]

Views are ``cost : swap : policy [: gap]`` (gap default GH = the historical gap, no transformation).

Pre-registered presets (Cost Model v2: S2 = the existing SS06A, W1 swap, G90 gap stress):
  wave2             (default) SS06A:W1:P0:G90 (acceptance), SS06B:W1:P0:G90 (G3), SS06A:W1:P2:G90 (G6), SS06A:W1:P3:G90 (P3 veto, acceptance
                    view only): 4 jobs per trial
  wave2_sensitivity REPORT ONLY (never a gate): {V2S0, V2S1, SS06A} x {SWAP0, W1, SWAPCUR} at G90, P0 (S0/S1/S2 x W0/W1/W2 side by side, D-089
                    condition 1) plus SS06A + W1 under GH, G50, G99, GMAX and the permanent-shift view G90P: 14 jobs per trial
Diagnostic presets of the first wave (kept; they do NOT use W1 or a gap view):
  acceptance : SS06A:SWAPCUR:P0
  gates      : SS06A:SWAPCUR:P0, SS06B:SWAPCUR:P0, SS06A:SWAPCUR:P2, SS06A:SWAPCUR:P3
  full       : {BASE, SS06A, SS06B} x {SWAP0, SWAPCUR, SWAP2X} under P0 and P2, plus SS06A:SWAPCUR:P3
A W1 view needs ``--rates`` and ``--w1-m-file`` (the manifest is refused without them); every job then passes them to the runner.
The manifest also carries the SHA-256 of every input file that exists when it is written (m file, rate table, catalogue, dataset manifest)
as ``--*-sha256`` arguments: the runner stops a job whose input changed afterwards, and because ``job_runner`` hashes the argv strings, a
manifest regenerated after such a change is a DIFFERENT manifest (the runner refuses to resume an old state with it). ``--code-commit``
is passed on for machines without git (the HSM).
Job names are ``<trial>.reference.<cost>.<swap>[.<gap>][.<policy>]`` (``evaluation_v2.ViewG.label``: no gap code for GH, no policy
code for P0). Output paths are relative (``res/<name>.json``). For the window ``is`` the manifest does NOT contain ``--allow-is``
unless ``--embed-allow-is`` is given: an unapproved run of such a manifest is refused by the runner. P3 belongs to the
acceptance view only (it is a veto, never a headline); the presets guarantee it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
from pathlib import Path

from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress, run_provenance

COSTS = ("BASE", "SS06A", "SS06B")
SWAPS = ("SWAP0", "SWAPCUR", "SWAP2X")
View = tuple[str, str, str, str]  # cost, swap, policy, gap
PRESETS: dict[str, list[View]] = {
    "wave2": [("SS06A", "W1", "P0", "G90"), ("SS06B", "W1", "P0", "G90"), ("SS06A", "W1", "P2", "G90"), ("SS06A", "W1", "P3", "G90")],
    "wave2_sensitivity": [*((c, s, "P0", "G90") for c in ("V2S0", "V2S1", "SS06A") for s in ("SWAP0", "W1", "SWAPCUR")),
                          *(("SS06A", "W1", "P0", g) for g in ("GH", "G50", "G99", "GMAX", "G90P"))],
    "acceptance": [("SS06A", "SWAPCUR", "P0", "GH")],
    "gates": [("SS06A", "SWAPCUR", "P0", "GH"), ("SS06B", "SWAPCUR", "P0", "GH"), ("SS06A", "SWAPCUR", "P2", "GH"),
              ("SS06A", "SWAPCUR", "P3", "GH")],
    "full": [*((c, s, p, "GH") for p in ("P0", "P2") for c in COSTS for s in SWAPS), ("SS06A", "SWAPCUR", "P3", "GH")],
}
DEFAULT_PRESET = "wave2"


def parse_views(text: str) -> list[View]:
    out: list[View] = []
    for item in text.split(","):
        parts = item.split(":")
        if len(parts) not in (3, 4):
            raise SystemExit(f"view {item!r}: expected COST:SWAP:POLICY[:GAP]")
        out.append((parts[0], parts[1], parts[2], parts[3] if len(parts) == 4 else "GH"))
    return out


def job_name(trial: str, cost: str, swap: str, policy: str, gap: str = "GH", engine: str = "reference") -> str:
    return f"{trial}.{engine}.{cost}.{swap}" + ("" if gap == "GH" else f".{gap}") + ("" if policy == "P0" else f".{policy}")


def build_jobs(registry: dict[str, dict[str, object]], views: list[View], *, python: str, script: str, curated: str,
               catalog: str, registry_path: str, window: str, mode: str = "rehearsal", months: str | None = None,
               embed_allow_is: bool = False, trials: set[str] | None = None, rates: str | None = None, w1_m_file: str | None = None,
               dataset_manifest: str | None = None, code_commit: str | None = None,
               hashes: dict[str, str] | None = None) -> list[dict[str, object]]:
    for _cost, swap, policy, gap in views:
        if policy not in ft.POLICIES:
            raise SystemExit(f"policy {policy}: the F families run {ft.POLICIES}")
        if gap not in gap_stress.GAP_VIEWS:
            raise SystemExit(f"gap {gap}: the choices are {gap_stress.GAP_VIEWS}")
        if swap == "W1" and not (rates and w1_m_file):
            raise SystemExit("a W1 view needs --rates and --w1-m-file")
    if len(set(views)) != len(views):
        raise SystemExit("duplicate view")
    jobs: list[dict[str, object]] = []
    for tid in sorted(registry):
        if trials is not None and tid not in trials:
            continue
        for cost, swap, policy, gap in views:
            name = job_name(tid, cost, swap, policy, gap)
            argv = [python, script, "--registry", registry_path, "--curated", curated, "--catalog", catalog, "--trial", tid,
                    "--window", window, "--cost", cost, "--swap", swap, "--gap", gap, "--policy", policy, "--mode", mode, "--out", "{out0}"]
            hashes = hashes or {}
            if swap == "W1":
                argv += ["--rates", str(rates), "--w1-m-file", str(w1_m_file)]
                for flag, key in (("--w1-m-sha256", "w1_m"), ("--rates-sha256", "rates")):
                    if key in hashes:
                        argv += [flag, hashes[key]]
            for flag, key in (("--catalog-sha256", "catalog"), ("--dataset-manifest-sha256", "dataset_manifest")):
                if key in hashes:
                    argv += [flag, hashes[key]]
            if dataset_manifest:
                argv += ["--dataset-manifest", dataset_manifest]
            if code_commit:
                argv += ["--code-commit", code_commit]
            if months:
                argv += ["--months", months]
            if embed_allow_is and window == "is":
                argv.append("--allow-is")
            jobs.append({"name": name, "argv": argv, "outputs": [f"res/{name}.json"], "expect_json": True})
    return jobs


def input_hashes(a: argparse.Namespace) -> dict[str, str]:
    """SHA-256 of the input files that exist now (a name that is not a file is skipped: the job will then fail on its own)."""
    out: dict[str, str] = {}
    for key, path in (("w1_m", a.w1_m_file), ("rates", a.rates), ("catalog", a.catalog), ("dataset_manifest", a.dataset_manifest)):
        if path and Path(path).is_file():
            out[key] = run_provenance.sha256_file(Path(path))
    if "dataset_manifest" not in out and Path(a.curated).is_dir():
        with contextlib.suppress(run_provenance.ProvenanceError):
            out["dataset_manifest"] = run_provenance.dataset_manifest(Path(a.curated))["sha256"]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("registry", "curated", "catalog", "python", "script", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--window", required=True, choices=("tierb", "is"))
    ap.add_argument("--preset", default=DEFAULT_PRESET, choices=sorted(PRESETS))
    ap.add_argument("--views", default=None, help="COST:SWAP:POLICY[:GAP],... (replaces --preset)")
    ap.add_argument("--rates", default=None)
    ap.add_argument("--w1-m-file", default=None)
    ap.add_argument("--dataset-manifest", default=None)
    ap.add_argument("--code-commit", default=None, help="git commit of the code; REQUIRED for a machine without git (the HSM), passed to every job")
    ap.add_argument("--mode", default="rehearsal", choices=("rehearsal", "full"))
    ap.add_argument("--trials", default="")
    ap.add_argument("--months", default=None)
    ap.add_argument("--embed-allow-is", action="store_true")
    a = ap.parse_args(argv)
    registry = ft.load_registry_v3(Path(a.registry))
    wanted = set(a.trials.split(",")) if a.trials else None
    if wanted is not None and not wanted <= set(registry):
        raise SystemExit(f"trial ids not in the registry: {sorted(wanted - set(registry))}")
    views = parse_views(a.views) if a.views else PRESETS[a.preset]
    jobs = build_jobs(registry, views, python=a.python, script=a.script, curated=a.curated, catalog=a.catalog, registry_path=a.registry,
                      window=a.window, mode=a.mode, months=a.months, embed_allow_is=a.embed_allow_is, trials=wanted, rates=a.rates,
                      w1_m_file=a.w1_m_file, dataset_manifest=a.dataset_manifest, code_commit=a.code_commit, hashes=input_hashes(a))
    Path(a.out).write_text(json.dumps({"jobs": jobs}, indent=1), encoding="utf-8")
    print(f"{len(jobs)} jobs for {len(wanted) if wanted else len(registry)} trials -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
