"""A per-output lock for batch jobs: a second copy of a job that is still running must not write to the same files.

Why (PREFREEZE_AUDIT M-2): ``research/tools/job_runner.py`` (frozen) requeues a job whose heartbeat is stale WITHOUT stopping the old
process. If the old one is only slow, two copies would write the same ``res/<job>.json`` and ``*.csv.gz``. The job itself therefore
takes ``<out>.lock`` first: a JSON file ``{"pid", "start", "host"}`` created with ``O_CREAT | O_EXCL``.

* a live holder (the pid exists AND its process start time matches the recorded one) -> ``RunBusy``; the second copy exits with
  code 75 and writes nothing;
* a dead holder (hard kill, power loss) or a pid that was reused by another process (start time differs) -> the lock is stale: it is
  moved aside with an atomic rename (only one contender wins), the leftovers of the dead run are removed and the lock is taken;
* ``release`` removes the lock only if it is still ours.

``process_start_time`` uses ``psutil`` when installed, else ``GetProcessTimes`` (Windows) or ``/proc/<pid>/stat`` (Linux); where none
works the pid alone decides.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import sys
from pathlib import Path
from typing import Any

BUSY_EXIT_CODE = 75  # EX_TEMPFAIL
START_TOLERANCE = 2.0  # seconds: the same process reads the same start time, a reused pid differs by far more


class RunBusy(RuntimeError):
    """Another live process holds the lock of this output."""


def process_start_time(pid: int) -> float | None:
    """Start time of process ``pid`` as a float (comparable only with values from this function), or ``None`` when it is not running."""
    try:
        import psutil

        try:
            return float(psutil.Process(pid).create_time())
        except psutil.NoSuchProcess:
            return None
    except ImportError:
        pass
    if os.name == "nt":
        return _start_time_windows(pid)
    return _start_time_posix(pid)


def _start_time_windows(pid: int) -> float | None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return 0.0 if ctypes.get_last_error() == 5 else None  # access denied: it exists, its start time is unknown (0.0 = skip the check)
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return None
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
            return 0.0
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime  # 100 ns since 1601
        return ticks / 1e7 - 11_644_473_600.0
    finally:
        kernel32.CloseHandle(handle)


def _start_time_posix(pid: int) -> float | None:
    stat = Path(f"/proc/{pid}/stat")
    try:
        text = stat.read_text(encoding="ascii")
    except OSError:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except PermissionError:
            return 0.0
        return 0.0  # exists, start time unknown (not Linux)
    fields = text.rsplit(")", 1)[1].split()
    return float(fields[19])  # starttime in clock ticks since boot (field 22 of proc(5))


def _same_process(recorded_start: float | None, pid: int) -> bool:
    now = process_start_time(pid)
    if now is None:
        return False
    if not recorded_start or not now:  # an unknown start time on either side: the pid alone decides
        return True
    return abs(now - recorded_start) <= START_TOLERANCE


class RunLock:
    """``with RunLock(path): ...`` or ``acquire()`` / ``release()``; ``path`` is the lock file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.held = False
        self.took_over_stale = False

    def _record(self) -> dict[str, Any]:
        return {"pid": os.getpid(), "start": process_start_time(os.getpid()) or 0.0, "host": socket.gethostname(), "python": sys.version.split()[0]}

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(5):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._holder_alive():
                    raise RunBusy(f"{self.path.name} is held by a running process: {self._read()}") from None
                self._move_stale_aside()
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(self._record()))
            self.held = True
            return
        raise RunBusy(f"could not take {self.path.name}: several processes contend for it")

    def _read(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def _holder_alive(self) -> bool:
        info = self._read()
        pid = info.get("pid")
        if not isinstance(pid, int):  # an unreadable lock file: stale
            return False
        return _same_process(info.get("start"), pid)

    def _move_stale_aside(self) -> None:
        aside = self.path.with_name(f"{self.path.name}.stale.{os.getpid()}")
        try:
            os.replace(self.path, aside)  # atomic: of several contenders exactly one moves it, the others see FileNotFoundError
        except FileNotFoundError:
            return
        self.took_over_stale = True
        with contextlib.suppress(OSError):
            aside.unlink()

    def release(self) -> None:
        if self.held and self._read().get("pid") == os.getpid():
            with contextlib.suppress(OSError):
                self.path.unlink()
        self.held = False

    def __enter__(self) -> RunLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def remove_leftovers(base: Path) -> list[str]:
    """Delete the partial files of a dead run of the output ``base`` (``<base>.json.tmp*``, ``<base>.*.csv.gz.tmp*``); names removed."""
    out: list[str] = []
    for p in sorted(base.parent.glob(base.name + ".*tmp*")) + sorted(base.parent.glob(base.name + ".tmp*")):
        with contextlib.suppress(OSError):
            p.unlink()
            out.append(p.name)
    return out
