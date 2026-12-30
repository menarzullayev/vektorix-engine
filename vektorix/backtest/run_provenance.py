"""What a wave-2 result file records about HOW it was produced (PREFREEZE_AUDIT H-1, M-10, D-9) and the checks on those inputs.

* ``code_hashes``: SHA-256 of every source file a run depends on (the reference engines and their windows, the cost and gap code,
  the data policy, the tick clock and the ingest flags, the metrics, the runner itself);
* ``resolve_commit``: the git commit of the code. ``--code-commit`` / ``VX_CODE_COMMIT`` win (the HSM has no git: the launcher passes
  the commit), else ``git rev-parse HEAD``; with neither the run FAILS (a result without a commit cannot be reproduced). If both a
  label and a working git exist and they differ, the run fails too;
* ``git_state``: whether the working tree was dirty and the SHA-256 of ``git status --porcelain``;
* ``environment``: python, numpy, NautilusTrader, tzdata, platform and the SHA-256 of the sorted ``name==version`` list of every
  installed distribution (the content of ``pip freeze``, without running pip);
* ``dataset_manifest``: the ingestion manifest of the curated folder (the highest ``vN``), mandatory;
* ``verify_expected_sha``: a job refuses to run when an input file (m file, rate table, catalogue, dataset manifest) no longer has the
  SHA-256 the manifest was generated with, so a file replaced after the manifest was written cannot slip into a half-finished wave.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[2]
CODE_FILES = (
    "vektorix/backtest/family_trials.py", "vektorix/backtest/run_provenance.py", "vektorix/backtest/run_lock.py",
    "vektorix/backtest/gap_stress.py", "vektorix/backtest/w1_swap.py", "vektorix/backtest/costs.py", "vektorix/backtest/data_policy.py",
    "vektorix/backtest/trials.py", "vektorix/backtest/metrics.py", "vektorix/backtest/mt5_ticks.py",
    "vektorix/backtest/f1_reference.py", "vektorix/backtest/f1_windows.py", "vektorix/backtest/f2_reference.py", "vektorix/backtest/f2_windows.py",
    "vektorix/backtest/f3_reference.py", "vektorix/backtest/f4_reference.py", "vektorix/adapters/market_data/exness_ingest.py")
SCRIPT_FILES = ("scripts/family_trial_run.py", "scripts/trial_run.py")
_COMMIT = re.compile(r"[0-9a-f]{40}")
#: fields of a result file that change with every run; the anchors of reproducibility are ``log_sha256`` and the ``sha256_of_rows`` of the files
VOLATILE_FIELDS = ("seconds", "peak_memory_mb", "ledger.recorded_at")


class ProvenanceError(RuntimeError):
    """An input needed to make the run reproducible is missing or differs from what was announced."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def code_hashes(root: Path = REPO) -> dict[str, str]:
    missing = [rel for rel in (*CODE_FILES, *SCRIPT_FILES) if not (root / rel).is_file()]
    if missing:
        raise ProvenanceError(f"code files missing for the digest: {missing}")
    return {rel: sha256_file(root / rel) for rel in (*CODE_FILES, *SCRIPT_FILES)}


def _git(*args: str, root: Path = REPO) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def resolve_commit(explicit: str | None = None, root: Path = REPO) -> str:
    label = explicit or os.environ.get("VX_CODE_COMMIT") or None
    if label is not None and not _COMMIT.fullmatch(label):
        raise ProvenanceError(f"code commit {label!r} is not a 40-digit hex SHA-1")
    head = (_git("rev-parse", "HEAD", root=root) or "").strip() or None
    if label is None and head is None:
        raise ProvenanceError("the code commit is unknown: no git here and no --code-commit / VX_CODE_COMMIT")
    if label is not None and head is not None and label != head:
        raise ProvenanceError(f"--code-commit {label[:12]} differs from the git HEAD {head[:12]} of the code that runs")
    return label or head or ""


def git_state(root: Path = REPO) -> dict[str, Any]:
    out = _git("status", "--porcelain", root=root)
    if out is None:
        return {"dirty": None, "status_sha256": None}
    return {"dirty": bool(out.strip()), "status_sha256": hashlib.sha256(out.encode()).hexdigest()}


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def environment() -> dict[str, Any]:
    pins = sorted(f"{d.metadata['Name'].lower()}=={d.version}" for d in metadata.distributions() if d.metadata["Name"])
    return {"python": sys.version.split()[0], "implementation": platform.python_implementation(), "numpy": np.__version__,
            "nautilus_trader": _version("nautilus_trader"), "tzdata": _version("tzdata"), "platform": platform.platform(),
            "pip_freeze_sha256": hashlib.sha256("\n".join(pins).encode()).hexdigest(), "packages": len(pins)}


def ledger_fields(commit: str | None = None) -> dict[str, Any]:
    """The run-ledger fields: code digests, commit, tree state, environment, the volatile field names and the UTC time of the record."""
    return {"code_sha256": code_hashes(), "git_commit": resolve_commit(commit), "git_state": git_state(), "environment": environment(),
            "volatile_fields": list(VOLATILE_FIELDS), "recorded_at": datetime.now(UTC).isoformat(timespec="seconds")}


def _manifest_rank(path: Path) -> tuple[int, str]:
    m = re.search(r"\.v(\d+)\.", path.name)
    return (int(m.group(1)) if m else 0, path.name)


def dataset_manifest(curated: Path, explicit: str | None = None) -> dict[str, str]:
    """``{"file", "sha256"}`` of ``--dataset-manifest`` or the highest ``INGESTION_MANIFEST*.json`` (by version number) in ``curated``."""
    if explicit:
        path = Path(explicit)
    else:
        found = sorted(curated.glob("INGESTION_MANIFEST*.json"), key=_manifest_rank)
        if not found:
            raise ProvenanceError(f"no INGESTION_MANIFEST*.json in {curated}; give --dataset-manifest")
        path = found[-1]
    if not path.is_file():
        raise ProvenanceError(f"dataset manifest {path} does not exist")
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ProvenanceError(f"dataset manifest {path.name} is not valid JSON: {exc}") from exc
    return {"file": path.name, "sha256": sha256_file(path)}


def verify_expected_sha(label: str, path: Path | None, expected: str | None) -> str | None:
    """Return the file's SHA-256; raise when ``expected`` is given and differs (or the file is missing)."""
    if expected is None:
        return None if path is None else sha256_file(path)
    if path is None or not path.is_file():
        raise ProvenanceError(f"{label}: the file is missing but the manifest expects SHA-256 {expected[:12]}")
    actual = sha256_file(path)
    if actual != expected:
        raise ProvenanceError(f"{label} changed after the manifest was written: expected {expected[:12]}, found {actual[:12]}")
    return actual
