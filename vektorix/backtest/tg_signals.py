"""Entry plans of the Telegram channel strategies (prereg-v4 TG spec, section 3). RESEARCH TOOL.

Every function reads completed bars only and returns plans: when the order is active, side, stop, target and the time of a
signal exit. No fill, no result. Bars are bid bars built from the Pro ticks; ``t`` of a plan is the CLOSE of its signal bar.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np

NEVER = 2**62
MIN_MS = 60_000


@dataclass(frozen=True)
class Plan:
    """Prices in points. Stop: ``stop_level`` or ``stop_dist`` from the fill. Target: ``tp_level``, ``tp_dist`` or ``tp_r``."""

    t: int  # ms: first tick at or after it may fill
    side: int
    stop_level: float | None = None
    stop_dist: float | None = None
    tp_level: float | None = None
    tp_dist: float | None = None
    tp_r: float | None = None
    exit_ms: int = NEVER  # market exit on the first tick at or after it
    limit: float | None = None  # limit entry: filled at this price on the first tick that reaches it, before ``expires``
    expires: int = NEVER
    soft_stop: bool = False  # the stop is only the sizing distance; the exit is ``exit_ms`` (close beyond the level)


@dataclass(frozen=True)
class Sym:
    point: float
    pip: float  # in price


SYMS = {"EURUSD": Sym(1e-5, 1e-4), "GBPUSD": Sym(1e-5, 1e-4), "XAUUSD": Sym(1e-3, 0.1)}


# ------------------------------------------------------------------ bars


def resample(b: SimpleNamespace, key: np.ndarray) -> SimpleNamespace:
    s = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    e = np.r_[s[1:], len(key)] - 1
    return SimpleNamespace(
        t=b.t[s], o=b.o[s], h=np.maximum.reduceat(b.h, s), l=np.minimum.reduceat(b.l, s), c=b.c[e],
        spr=b.spr[s], v=np.add.reduceat(b.v, s),
    )  # fmt: skip


def bars(m1: SimpleNamespace, minutes: int) -> SimpleNamespace:
    out = resample(m1, m1.t // (minutes * MIN_MS))
    out.end = (out.t // (minutes * MIN_MS) + 1) * (minutes * MIN_MS)
    return out


def server_day(t_ms: np.ndarray) -> np.ndarray:
    """Server day (17:00 New York close); Saturday/Sunday stubs belong to Monday."""
    hours, inv = np.unique(t_ms // 3_600_000, return_inverse=True)
    ny = ZoneInfo("America/New_York")
    off = np.array([datetime.fromtimestamp(h * 3600, ny).utcoffset().total_seconds() for h in hours.tolist()])
    day = ((hours * 3600 + off.astype(np.int64) + 7 * 3600) // 86_400)[inv]
    wd = (day + 3) % 7  # 0 = Monday
    return np.where(wd >= 5, day + 7 - wd, day)


# ------------------------------------------------------------------ indicators


def sma(x, n):
    out = np.full(len(x), np.nan)
    c = np.cumsum(np.r_[0.0, x])
    out[n - 1 :] = (c[n:] - c[:-n]) / n
    return out


def smooth(x, alpha):
    out = np.empty(len(x))
    acc = x[0]
    for i, v in enumerate(x.tolist()):
        acc += alpha * (v - acc)
        out[i] = acc
    return out


def ema(x, n):
    return smooth(x, 2 / (n + 1))


def tr(b):
    pc = np.r_[b.c[0], b.c[:-1]]
    return np.maximum(b.h - b.l, np.maximum(np.abs(b.h - pc), np.abs(b.l - pc)))


def atr(b, n):
    return smooth(tr(b), 1 / n)


def rsi(x, n):
    d = np.diff(x, prepend=x[0])
    up, dn = smooth(np.maximum(d, 0), 1 / n), smooth(np.maximum(-d, 0), 1 / n)
    return 100 * up / np.maximum(up + dn, 1e-300)


def roll(x, n, f):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1 :] = f(np.lib.stride_tricks.sliding_window_view(x, n), axis=1)
    return out


def hi(x, n):
    return roll(x, n, np.max)


def lo(x, n):
    return roll(x, n, np.min)


def prev(x, k=1):
    return np.r_[np.full(k, x[0]), x[:-k]]


def pivots(x, left, right, high=True):
    """{confirmation bar: pivot bar}"""
    if len(x) < left + right + 1:
        return {}
    w = np.lib.stride_tricks.sliding_window_view(x, left + right + 1)
    ext = w.max(axis=1) if high else w.min(axis=1)
    i = np.flatnonzero(w[:, left] == ext)
    return {int(k) + left + right: int(k) + left for k in i}


def supertrend(src, a, mult, c):
    up, dn = (src - mult * a).tolist(), (src + mult * a).tolist()
    cl = c.tolist()
    d, lst, sst, cur = np.ones(len(c), dtype=np.int8), up[0], dn[0], 1
    for t in range(len(c)):
        if t:
            u = max(up[t], lst) if cl[t - 1] > lst else up[t]
            s = min(dn[t], sst) if cl[t - 1] < sst else dn[t]
            if cur < 0 and cl[t] > sst:
                cur = 1
            elif cur > 0 and cl[t] < lst:
                cur = -1
            lst, sst = u, s
        d[t] = cur
    return d


def reversing(plans: list[Plan]) -> list[Plan]:
    """The source replaces a position on the opposite signal: that signal's time is the signal exit."""
    out, after = [], {1: NEVER, -1: NEVER}
    for p in reversed(plans):
        out.append(replace(p, exit_ms=after[-p.side]))
        after[p.side] = p.t
    return out[::-1]


# ------------------------------------------------------------------ strategies (bars in price, plans in points)


def rsi_signals(b, q):
    r = rsi(b.c, 14)
    body = np.abs(b.c - b.o)
    strong = body >= 1.2 * sma(body, 20)
    zone = np.select([r >= 79.9, r >= 67.9, r <= 19.9, r <= 34.9], [2, 1, -2, -1], 0)
    fired, out = set(), []
    for t, (z, s, up) in enumerate(zip(zone.tolist(), strong.tolist(), (b.c > b.o).tolist(), strict=True)):
        fired &= {z}
        if (abs(z) == 2 or (z != 0 and s and (not up if z > 0 else up))) and z not in fired:
            fired.add(z)
            out.append(Plan(int(b.end[t]), -1 if z > 0 else 1, stop_dist=70 * q.pip / q.point, tp_dist=80 * q.pip / q.point))
    return out


def pirate(m1, m15, q, cent_spread):
    """``cent_spread``: the EA sees the Cent quote (Pro spread widened); its 3 pip spread limit is read at the signal."""
    fast = rsi(m15.c, 6)
    ma = sma((m15.h + m15.l) / 2, 8)
    k = np.searchsorted(m15.t, m1.t // 900_000 * 900_000) - 1  # last closed M15 bar
    slow = rsi(m1.c, 20)
    night = (m1.t // 3_600_000) % 24 == 0
    spr = cent_spread * m1.spr
    ask = m1.c + spr
    night &= spr <= 3 * q.pip
    buy = night & (k >= 8) & ((fast[k] < 30) | (slow < 36)) & (ma[k] >= ask + 2 * q.pip)
    sell = night & (k >= 8) & ((fast[k] > 70) | (slow > 64)) & (ma[k] <= m1.c - 2 * q.pip)
    out, last = [], 0
    for t in np.flatnonzero(buy | sell).tolist():
        side = 1 if buy[t] and last != 1 else -1 if sell[t] and last != -1 else 0
        if side:
            out.append(Plan(int(m1.end[t]), side, stop_dist=35 * q.pip / q.point, tp_dist=20 * q.pip / q.point))
            last = side
    return out


def topbottom(m1, q, cent_spread):
    width = 4 * np.sqrt(np.maximum(sma(m1.c**2, 20) - sma(m1.c, 20) ** 2, 0))
    hh, ll = hi(m1.h, 110), lo(m1.l, 110)
    wpr = -100 * (hh - m1.c) / np.maximum(hh - ll, 1e-12)
    hour = (m1.t // 3_600_000) % 24
    ok = ((hour >= 18) | (hour < 2)) & (width > 150 * q.point) & (width < 1000 * q.point) & (cent_spread * m1.spr <= 50 * q.point)
    leave = {1: m1.end[wpr > -5], -1: m1.end[wpr < -95]}
    out, armed = [], {1: True, -1: True}
    for t in np.flatnonzero((wpr < -95) | (wpr > -5)).tolist():
        side = 1 if wpr[t] < -95 else -1
        armed[-side] = True
        if ok[t] and armed[side]:
            armed[side] = False
            i = int(np.searchsorted(leave[side], m1.end[t], side="right"))
            out.append(Plan(int(m1.end[t]), side, stop_dist=800, tp_dist=300,
                            exit_ms=int(leave[side][i]) if i < len(leave[side]) else NEVER))  # fmt: skip
    return out


def amd(b, q):
    a = atr(b, 14)
    top, bot = hi(b.h, 10), lo(b.l, 10)
    flat = (top - bot) <= 1.5 * a
    vol_ok = b.v > sma(b.v, 20)
    rng = np.maximum(b.h - b.l, 1e-12)
    low_wick = (np.minimum(b.o, b.c) - b.l) / rng
    up_wick = (b.h - np.maximum(b.o, b.c)) / rng
    out, box, used, left = [], None, set(), 0
    for t in range(20, len(b.c)):
        if flat[t]:
            if left != -1:
                used = set()
            box, left = (top[t], bot[t]), -1
            continue
        if left == -1:
            left = 30
        if box is None or left <= 0:
            continue
        left -= 1
        for side, hit in (
            (1, b.l[t] < box[1] and b.c[t] > box[1] and low_wick[t] >= 0.3),
            (-1, b.h[t] > box[0] and b.c[t] < box[0] and up_wick[t] >= 0.3),
        ):
            if hit and vol_ok[t] and side not in used:
                out.append(Plan(int(b.end[t]), side, stop_dist=1.5 * a[t] / q.point, tp_r=2.0))
                used.add(side)
    return out


def gainz(b, q):
    a = atr(b, 14)
    r = rsi(b.c, 14)
    stable = np.abs(b.c - b.o) / np.maximum(tr(b), 1e-12) > 0.7
    po, pc = prev(b.o), prev(b.c)
    buy = (pc < po) & (b.c > b.o) & (b.c > po) & stable & (r < 80) & (b.c < prev(b.c, 10))
    sell = (pc > po) & (b.c < b.o) & (b.c < po) & stable & (r > 20) & (b.c > prev(b.c, 10))
    out, last = [], 0
    for t in np.flatnonzero(buy | sell).tolist():
        side = 1 if buy[t] else -1
        if t >= 20 and side != last:
            out.append(Plan(int(b.end[t]), side, stop_dist=a[t] / q.point, tp_r=2.0))
            last = side
    return reversing(out)


def dtc(b, q):
    lines = np.array([ema(b.c, n) for n in (30, 35, 40, 45, 50, 60)])
    d = np.diff(lines, axis=0)
    up, dn = (d < 0).all(axis=0), (d > 0).all(axis=0)
    new_up, new_dn = up & ~prev(up).astype(bool), dn & ~prev(dn).astype(bool)
    return [
        Plan(int(b.end[t]), 1 if new_up[t] else -1, stop_dist=0.0025 * b.c[t] / q.point, tp_r=1.0)
        for t in np.flatnonzero(new_up | new_dn).tolist()
        if t >= 60
    ]


def alpha_hunter(b, q):
    a = atr(b, 14)
    upper, lower = ema(b.h, 20), ema(b.l, 20)
    um, dm = b.h - prev(b.h), prev(b.l) - b.l
    pdm = smooth(np.where((um > dm) & (um > 0), um, 0.0), 1 / 14)
    mdm = smooth(np.where((dm > um) & (dm > 0), dm, 0.0), 1 / 14)
    dx = 100 * np.abs(pdm - mdm) / np.maximum(pdm + mdm, 1e-300)
    ok = (smooth(dx, 1 / 14) >= 20) & (b.v > sma(b.v, 20))
    top, bot = upper + a, lower - a
    buy = (b.c > top) & (prev(b.c) <= prev(top)) & ok
    sell = (b.c < bot) & (prev(b.c) >= prev(bot)) & ok
    out, last = [], 0
    for t in np.flatnonzero(buy | sell).tolist():
        side = 1 if buy[t] else -1
        if t >= 40 and side != last:
            out.append(Plan(int(b.end[t]), side, stop_level=(lower[t] if side > 0 else upper[t]) / q.point, tp_r=1.0))
            last = side
    return reversing(out)


def supertrend_arrows(b, q):
    a10, a14 = atr(b, 10), atr(b, 14)
    d = supertrend(b.c, a10, 7.0, b.c)
    ma = sma(b.c, 20)
    sig = (d != prev(d)) & (np.abs(b.c - prev(b.c)) > 0.1 * a14) & np.where(d > 0, b.c > ma, b.c < ma)
    return [Plan(int(b.end[t]), int(d[t]), stop_dist=3 * a14[t] / q.point, tp_r=1.0) for t in np.flatnonzero(sig).tolist() if t >= 30]


def shoh(b, q):
    a = atr(b, 14)
    body = np.abs(b.c - b.o)
    big = body > sma(body, 10)
    disp_up = (b.c > b.o) & big & (b.c > prev(b.h))
    disp_dn = (b.c < b.o) & big & (b.c < prev(b.l))
    ph, pl = pivots(b.h, 7, 7), pivots(b.l, 7, 7, high=False)
    sh = sl = None
    low_at = high_at = last_at = -100
    out, last = [], 0
    for t in range(15, len(b.c)):
        if t in ph:
            sh = b.h[ph[t]]
        if t in pl:
            sl = b.l[pl[t]]
        if sl is not None and b.l[t] < sl and b.c[t] > sl:
            low_at = t
        if sh is not None and b.h[t] > sh and b.c[t] < sh:
            high_at = t
        side = 1 if disp_up[t] and t - low_at <= 3 else -1 if disp_dn[t] and t - high_at <= 3 else 0
        if side and side != last and t - last_at > 5:
            out.append(Plan(int(b.end[t]), side, stop_dist=1.5 * a[t] / q.point, tp_r=1.0))
            last, last_at = side, t
    return out


def aziz(b, q):
    a, r = atr(b, 14), rsi(b.c, 14)
    ph, pl = pivots(b.h, 5, 5), pivots(b.l, 5, 5, high=False)
    lo20, hi20 = lo(b.l, 20), hi(b.h, 20)
    out, highs, lows, lines = [], [], [], {}
    for t in range(40, len(b.c)):
        for side, piv, store, ext in ((1, ph, highs, b.h), (-1, pl, lows, b.l)):
            if t not in piv:
                continue
            store.append(piv[t])
            if len(store) < 2:
                continue
            i, j = store[-2], store[-1]
            slope = (ext[j] - ext[i]) / (j - i)
            if j - i > 30 or side * slope >= 0 or abs(slope) / a[t] > 0.15:
                continue
            seg = b.l[i : j + 1] if side > 0 else b.h[i : j + 1]
            m = i + int(seg.argmin() if side > 0 else seg.argmax())
            other = lows if side > 0 else highs
            oext = b.l if side > 0 else b.h
            div = len(other) >= 2 and (
                side * (oext[other[-2]] - oext[other[-1]]) > 0 and side * (r[other[-1]] - r[other[-2]]) > 0
            )
            if (r[m] <= 35 if side > 0 else r[m] >= 65) or div:
                lines[side] = (j, ext[j], slope)
        # bar t: pivots confirmed by its close first, then its break (a later pivot never judges it)
        for side, (j, y, slope) in list(lines.items()):
            now, before = y + slope * (t - j), y + slope * (t - 1 - j)
            if side * (b.c[t] - now) > 0 and side * (b.c[t - 1] - before) <= 0:
                level = lo20[t] if side > 0 else hi20[t]
                out.append(Plan(int(b.end[t]), side, stop_level=level / q.point, tp_r=1.0))
                del lines[side]
    return out


def yetim(b, m1, q, cent_spread):
    """Limit order at the orphan candle's extreme, live after the 1:1 validation, for 50 bars from the pattern."""
    green = b.c - b.o >= q.point
    red = b.o - b.c >= q.point
    pend, out = [], []
    for t in range(5, len(b.c)):
        keep = []
        for p in pend:
            side, entry, stop, guard, target, born = p
            if t - born > 50 or ((b.l[t] <= guard) if side > 0 else (b.h[t] >= guard)):
                continue
            if (b.h[t] >= target) if side > 0 else (b.l[t] <= target):
                last = min(born + 50, len(b.c) - 1)
                a, z = np.searchsorted(m1.t, [b.end[t], b.end[last]])
                reach = (m1.l[a:z] + cent_spread * m1.spr[a:z] <= entry) if side > 0 else (m1.h[a:z] >= entry)
                if reach.any():
                    out.append(Plan(int(m1.t[a + int(reach.argmax())]), side, limit=entry / q.point, stop_level=stop / q.point,
                                    tp_r=1.0, expires=int(b.end[last])))  # fmt: skip
                continue
            keep.append(p)
        pend = keep
        for side, same, opp in ((1, green, red), (-1, red, green)):
            if not (same[t - 4] and same[t - 3] and same[t - 2] and opp[t - 1] and same[t]):
                continue
            if not (b.h[t - 2] > b.h[t - 4] if side > 0 else b.l[t - 2] < b.l[t - 4]):
                continue
            if side * (b.c[t] - b.c[t - 1]) <= 0:
                continue
            low, high = min(b.l[t - 4], b.l[t - 1]), max(b.h[t], b.h[t - 2])
            rng = b.h[t - 1] - b.l[t - 1]
            entry = b.h[t - 1] if side > 0 else b.l[t - 1]
            stop = b.l[t - 1] - rng if side > 0 else b.h[t - 1] + rng
            guard, target = (low, high + (high - low)) if side > 0 else (high, low - (high - low))
            pend.append((side, entry, stop, guard, target, t))
    return sorted(out, key=lambda p: p.t)


def golden_fibo(b, q):
    a, e = atr(b, 14), ema(b.c, 50)
    ph, pl = pivots(b.h, 20, 20), pivots(b.l, 20, 20, high=False)
    body = np.abs(b.c - b.o)
    rng = np.maximum(b.h - b.l, 1e-12)
    low_w = (np.minimum(b.o, b.c) - b.l) / rng
    up_w = (b.h - np.maximum(b.o, b.c)) / rng
    H = L = None
    setup, out = None, []
    for t in range(60, len(b.c)):
        fresh = 0
        if t in ph:
            H, fresh = (b.h[ph[t]], ph[t]), 1
        if t in pl:
            L, fresh = (b.l[pl[t]], pl[t]), -1
        if fresh and H and L and abs(H[0] - L[0]) >= 5 * a[t]:
            setup = (1 if H[1] > L[1] else -1, H[0], L[0])
        if not setup:
            continue
        side, top, bot = setup
        size = top - bot
        end, start = (top, bot) if side > 0 else (bot, top)
        if side * (b.c[t] - start) < 0:
            setup = None
            continue
        z1, z2 = sorted((end - side * 0.5 * size, end - side * 0.618 * size))
        if not (b.l[t] <= z2 and b.h[t] >= z1) or side * (b.c[t] - e[t]) <= 0 or side * (b.c[t] - b.o[t]) <= 0:
            continue
        o1, c1 = b.o[t - 1], b.c[t - 1]
        engulf = side * (c1 - o1) < 0 and side * (b.c[t] - o1) >= 0 and side * (c1 - b.o[t]) >= 0
        o2, c2 = b.o[t - 2], b.c[t - 2]
        star = side * (c2 - o2) < 0 and body[t - 1] < 0.3 * body[t - 2] and side * (b.c[t] - (o2 + c2) / 2) > 0
        pin = (low_w[t] if side > 0 else up_w[t]) >= 0.55 and (up_w[t] if side > 0 else low_w[t]) <= 0.2
        if engulf or star or pin:
            out.append(Plan(int(b.end[t]), side, stop_level=(start - side * 0.02 * size) / q.point,
                            tp_level=(end + side * 0.272 * size) / q.point))  # fmt: skip
            setup = None
    return out


def trend_fibo(b, q):
    a = atr(b, 14)
    ph, pl = pivots(b.h, 7, 7), pivots(b.l, 7, 7, high=False)
    highs, lows, lines, out = [], [], {}, []
    for t in range(60, len(b.c)):
        for side, piv, store, ext in ((1, ph, highs, b.h), (-1, pl, lows, b.l)):
            if t in piv:
                store.append(piv[t])
                if len(store) >= 2:
                    i, j = store[-2], store[-1]
                    if side * (ext[i] - ext[j]) > 0:
                        lines[side] = (j, ext[j], (ext[j] - ext[i]) / (j - i))
        for side, (j, y, slope) in list(lines.items()):
            now, before = y + slope * (t - j), y + slope * (t - 1 - j)
            if side * (b.c[t] - now) > 0 and side * (b.c[t - 1] - before) <= 0:
                n = min(max(t - j, 5), 60)
                level = b.l[t - n + 1 : t + 1].min() if side > 0 else b.h[t - n + 1 : t + 1].max()
                if side * (b.c[t] - level) <= 0:
                    level = b.c[t] - side * 1.5 * a[t]
                out.append(Plan(int(b.end[t]), side, stop_level=level / q.point, tp_r=0.618))
                del lines[side]
    return out


def madrimov(b, h4, q):
    """Chart H1, higher timeframe H4 as the source maps it (``h4``: closed H4 bars)."""
    a = atr(b, 14)
    e75, e90 = ema(b.c, 75), ema(b.c, 90)
    h75, h90 = ema(h4.c, 75), ema(h4.c, 90)
    k = np.searchsorted(h4.end, b.end, "right") - 1  # last H4 bar closed by the close of the chart bar
    trend = np.where(k >= 90, np.sign(h75[k] - h90[k]), 0)
    top, bot = np.maximum(e75, e90), np.minimum(e75, e90)
    slope, sep = e75 - prev(e75, 5), np.abs(e75 - e90)
    bull = (e75 > e90) & (slope > 0.05 * a) & (sep > 0.15 * a)
    bear = (e75 < e90) & (-slope > 0.05 * a) & (sep > 0.15 * a)
    h5, l5 = hi(b.h, 5), lo(b.l, 5)
    inside = (b.l <= top) & (b.h >= bot)
    out, leg, hl, ll, hx, lx, touched = [], 0, None, None, True, True, False
    for t in range(10, len(b.c)):
        new = 0 if b.h[t - 5] > h5[t] else 1 if b.l[t - 5] < l5[t] else leg
        if new != leg:
            if new == 1:
                ll, lx = b.l[t - 5], False
            else:
                hl, hx = b.h[t - 5], False
            leg = new
        up = hl is not None and not hx and b.c[t] > hl >= b.c[t - 1]
        dn = ll is not None and not lx and b.c[t] < ll <= b.c[t - 1]
        was = touched
        if inside[t]:
            touched = True
        if up:
            hx = True
        if dn:
            lx = True
        if up or dn:
            touched = False
        side = 1 if up and bull[t] and trend[t] > 0 else -1 if dn and bear[t] and trend[t] < 0 else 0
        if t > 200 and was and side:
            out.append(Plan(int(b.end[t]), side, stop_dist=1.5 * a[t] / q.point, tp_dist=2 * a[t] / q.point))
    return out


def nr_setups(h, low, look=20):
    """PR #11 ``nr_setups``: the n-bar range (n = 2..20) is below each of the previous 20 n-bar ranges. ``(bar, n)`` of new setups."""
    view = np.lib.stride_tricks.sliding_window_view
    rank = np.full((21, len(h)), 99)
    for n in range(2, 21):
        r = np.full(len(h), np.iinfo(np.int64).max // 4, dtype=np.int64)
        r[n - 1 :] = view(h, n).max(axis=1) - view(low, n).min(axis=1)
        floor = np.full(len(h), -np.inf)
        floor[look:] = view(r.astype(float), look).min(axis=1)[:-1]
        is_nr = r < floor
        up = np.zeros(len(h), dtype=np.int64)
        up[1:] = r[:-1] <= r[1:]
        cnt = np.cumsum(up)
        cnt[look:] = cnt[look:] - cnt[:-look]
        is_nr[: 2 * look] = False
        rank[n, is_nr] = cnt[is_nr]
    now = (rank < 99).any(axis=0)
    new = now.copy()
    new[1:] &= ~now[:-1]
    bar = np.flatnonzero(new)
    return bar, rank[:, bar].argmin(axis=0)


def smart_nr(b, q):
    """The indicator as the author describes it (PR #11 ``nr_bar_close``): trigger from the setup bar on, EMA200 filter,
    target 2 box heights beyond the broken edge, stop = a close beyond the opposite edge."""
    h, low, c = (np.rint(x / q.point).astype(np.int64) for x in (b.h, b.l, b.c))
    bar, n = nr_setups(h, low)
    new = dict(zip(bar.tolist(), n.tolist(), strict=True))
    e = ema(c.astype(float), 200)
    pend, end_bar, out = None, -(10**9), []
    for t in range(999, len(c)):
        if t in new:
            left = t - new[t] + 1
            pend = (int(h[left : t + 1].max()), int(low[left : t + 1].min()), left)
        if not pend:
            continue
        top, bot, left = pend
        side = 1 if h[t] >= top and c[t] > e[t] else -1 if low[t] <= bot and c[t] < e[t] else 0
        if not side:
            continue
        pend = None
        if left <= end_bar:
            continue
        end_bar = t + 50
        edge, far = (top, bot) if side > 0 else (bot, top)
        beyond = np.flatnonzero((c[t + 1 :] - far) * side < 0)
        out.append(Plan(int(b.end[t]), side, stop_level=far, tp_level=edge + side * 2 * max(top - bot, 1), soft_stop=True,
                        exit_ms=int(b.end[t + 1 + beyond[0]]) if len(beyond) else NEVER))  # fmt: skip
    return out


# ------------------------------------------------------------------ trials

# name -> (timeframe minutes, instruments); Turtle (D1) is replayed by the runner itself
ALL = ("EURUSD", "GBPUSD", "XAUUSD")
STRATEGIES: dict[str, tuple[int, tuple[str, ...]]] = {
    "rsi": (5, ALL),
    "pirate": (1, ALL),
    "topbottom": (1, ("EURUSD", "GBPUSD")),
    "amd": (60, ALL),
    "gainz": (60, ALL),
    "dtc": (60, ALL),
    "alpha": (60, ALL),
    "supertrend": (60, ALL),
    "shoh": (60, ALL),
    "aziz": (60, ALL),
    "yetim": (60, ALL),
    "golden": (60, ALL),
    "trendfibo": (60, ALL),
    "madrimov": (60, ALL),
    "turtle20": (1440, ALL),
    "nr": (15, ("XAUUSD",)),
}
TRIALS: dict[str, tuple[str, str]] = {f"TG-{n}-{s}": (n, s) for n, (_, syms) in STRATEGIES.items() for s in syms}


def plans(name: str, symbol: str, m1: SimpleNamespace, cent_spread: float) -> list[Plan]:
    q = SYMS[symbol]
    tf = STRATEGIES[name][0]
    if name == "topbottom":
        return topbottom(bars(m1, 1), q, cent_spread)
    if name == "pirate":
        return pirate(bars(m1, 1), bars(m1, 15), q, cent_spread)
    b = bars(m1, tf)
    if name == "yetim":
        return yetim(b, m1, q, cent_spread)
    if name == "madrimov":
        return madrimov(b, bars(m1, 240), q)
    fn = {"rsi": rsi_signals, "amd": amd, "gainz": gainz, "dtc": dtc, "alpha": alpha_hunter, "supertrend": supertrend_arrows,
          "shoh": shoh, "aziz": aziz, "golden": golden_fibo, "trendfibo": trend_fibo, "nr": smart_nr}[name]  # fmt: skip
    return fn(b, q)
