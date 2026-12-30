"""Strategy adapters for XAUUSD H1 backtests (BT-6 / BT-8).

BaseH1Adapter provides shared infrastructure: Wilder ATR, session filter,
warmup gate, same-side suppression, and Signal construction with sl_price/tp_price.

BT-6 strategies (1-11 + London standalone):
  DonchianBreakoutAdapter  — 20-period high/low channel breakout
  BollingerBreakoutAdapter — 20-period, 2.0 std-dev band breakout  (momentum flavor)
  SuperTrendAdapter        — 10/3.0 SuperTrend flip signal
  RSIMomentumAdapter       — RSI14 cross above/below 50
  MACDCrossoverAdapter     — MACD 12/26/9 signal-line crossover
  KeltnerBreakoutAdapter   — EMA(20) ± 2×ATR(10) channel breakout
  ChandelierExitAdapter    — 22-bar, 3×ATR Chandelier trend-flip
  TripleEMAAdapter         — EMA 5/13/21 full alignment flip
  MomentumROCAdapter       — Dual ROC 10-bar/50-bar directional filter
  SwingMomentumAdapter     — 10-bar swing high/low + EMA(50) trend filter
  LondonBreakoutAdapter    — 03-07 UTC range, 07-10 UTC trade (standalone)

BT-8 additions (12-19):
  CCIBreakoutAdapter       — CCI(20) > +100 / < -100 momentum breakout
  ParabolicSARAdapter      — Parabolic SAR flip (0.02/0.20 default)
  DualSMAAdapter           — SMA(10) × SMA(50) crossover
  HeikinAshiAdapter        — 2 consecutive HA candle color change
  WilliamsPctRAdapter      — Williams %R exit from oversold/overbought zones
  PriceChannelHLAdapter    — N-bar high/low channel on bar.high / bar.low
  ATRMeanReversionAdapter  — Price > EMA50 ± 1.5×ATR → counter-trend
  MomentumPullbackAdapter  — EMA50 trend + EMA8 pullback re-entry
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar as VktBar


# ── Base ───────────────────────────────────────────────────────────────────────

class BaseH1Adapter:
    """Shared infrastructure for H1 tournament strategies.

    Subclasses override _update_indicators(bar, atr) and _check_entry(bar).
    ATR (14-period Wilder) is computed by the base and passed to _update_indicators.
    Signal construction uses atr × stop_atr_mult for SL and × rr_ratio for TP.
    """

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        lot_size: Quantity | None = None,
        atr_period: int = 14,
        stop_atr_mult: float = 2.0,
        rr_ratio: float = 2.0,
        session_start_utc: int = 7,
        session_end_utc: int = 16,
        warmup_bars: int = 60,
    ) -> None:
        self._instrument = instrument
        self._sid = strategy_id
        self._lot_size = lot_size or Quantity(Decimal("0.01"))
        self._stop_atr_mult = Decimal(str(stop_atr_mult))
        self._rr_ratio = Decimal(str(rr_ratio))
        self._session_start = session_start_utc
        self._session_end = session_end_utc
        self._warmup = warmup_bars
        self._n_atr = atr_period

        self._prev_close: float | None = None
        self._atr: float | None = None
        self._bar_count = 0
        self._last_side: Side | None = None

    def _w(self, n: int, prev: float | None, val: float) -> float:
        return val if prev is None else prev * (n - 1) / n + val / n

    def _update_atr(self, bar: VktBar) -> float:
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)
        tr = (h - l) if self._prev_close is None else max(
            h - l, abs(h - self._prev_close), abs(l - self._prev_close),
        )
        self._prev_close = c
        self._atr = self._w(self._n_atr, self._atr, tr)
        return self._atr if self._atr is not None else (h - l)

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        """Override: update strategy-specific indicators. Called every bar."""

    def _check_entry(self, bar: VktBar) -> Side | None:
        """Override: return BUY/SELL or None. Called only during session, post-warmup."""
        return None

    def on_bar(self, bar: VktBar) -> Signal | None:
        self._bar_count += 1
        atr = self._update_atr(bar)
        self._update_indicators(bar, atr)

        if self._bar_count < self._warmup or self._atr is None:
            return None
        if not (self._session_start <= bar.timestamp.value.hour < self._session_end):
            return None

        side = self._check_entry(bar)
        if side is None or side == self._last_side:
            return None

        close = bar.close.value
        atr_d = Decimal(str(round(self._atr, 5)))
        sl_dist = atr_d * self._stop_atr_mult
        tp_dist = sl_dist * self._rr_ratio
        sl_price = close - sl_dist if side is Side.BUY else close + sl_dist
        tp_price = close + tp_dist if side is Side.BUY else close - tp_dist

        self._last_side = side
        return Signal(
            instrument=self._instrument,
            side=side,
            strategy_instance_id=self._sid,
            timestamp=bar.timestamp,
            requested_size=self._lot_size,
            sl_price=sl_price,
            tp_price=tp_price,
        )


# ── 1. Donchian Channel Breakout ──────────────────────────────────────────────

class DonchianBreakoutAdapter(BaseH1Adapter):
    """Close breaks above/below the prior N-bar high/low channel."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 20, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._period = period
        self._highs: deque[float] = deque(maxlen=period)
        self._lows: deque[float] = deque(maxlen=period)
        self._ch_high: float | None = None
        self._ch_low: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        if len(self._highs) == self._period:
            self._ch_high = max(self._highs)
            self._ch_low = min(self._lows)
        self._highs.append(float(bar.high.value))
        self._lows.append(float(bar.low.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._ch_high is None or self._ch_low is None:
            return None
        c = float(bar.close.value)
        if c > self._ch_high:
            return Side.BUY
        if c < self._ch_low:
            return Side.SELL
        return None


# ── 2. Bollinger Band Breakout ────────────────────────────────────────────────

class BollingerBreakoutAdapter(BaseH1Adapter):
    """Momentum breakout: close > upper BB → BUY, close < lower BB → SELL."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 20, num_std: float = 2.0, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._period = period
        self._num_std = num_std
        self._closes: deque[float] = deque(maxlen=period)
        self._upper: float | None = None
        self._lower: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        self._closes.append(float(bar.close.value))
        if len(self._closes) < self._period:
            return
        cls = list(self._closes)
        mean = sum(cls) / self._period
        std = (sum((x - mean) ** 2 for x in cls) / self._period) ** 0.5
        self._upper = mean + self._num_std * std
        self._lower = mean - self._num_std * std

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._upper is None or self._lower is None:
            return None
        c = float(bar.close.value)
        if c > self._upper:
            return Side.BUY
        if c < self._lower:
            return Side.SELL
        return None


# ── 3. SuperTrend ─────────────────────────────────────────────────────────────

class SuperTrendAdapter(BaseH1Adapter):
    """SuperTrend(10, 3.0): signal on bull/bear trend flip."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, st_period: int = 10, st_mult: float = 3.0, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._n_st = st_period
        self._st_mult = st_mult
        self._st_pc: float | None = None
        self._st_atr: float | None = None
        self._st_upper: float | None = None
        self._st_lower: float | None = None
        self._st_trend: int | None = None
        self._prev_trend: int | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)
        tr = (h - l) if self._st_pc is None else max(
            h - l, abs(h - self._st_pc), abs(l - self._st_pc),
        )
        self._st_pc = c
        self._st_atr = self._w(self._n_st, self._st_atr, tr)
        if self._st_atr is None:
            return

        hl2 = (h + l) / 2
        bu = hl2 + self._st_mult * self._st_atr
        bl = hl2 - self._st_mult * self._st_atr

        if self._st_upper is None:
            self._st_upper, self._st_lower, self._st_trend = bu, bl, 1
            return

        pu, pl = self._st_upper, self._st_lower
        self._prev_trend = self._st_trend
        self._st_upper = bu if bu < pu or c > pu else pu
        self._st_lower = bl if bl > pl or c < pl else pl

        if self._prev_trend == 1:
            self._st_trend = -1 if c < self._st_lower else 1
        else:
            self._st_trend = 1 if c > self._st_upper else -1

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._prev_trend is None or self._st_trend is None:
            return None
        if self._prev_trend == -1 and self._st_trend == 1:
            return Side.BUY
        if self._prev_trend == 1 and self._st_trend == -1:
            return Side.SELL
        return None


# ── 4. RSI Momentum ───────────────────────────────────────────────────────────

class RSIMomentumAdapter(BaseH1Adapter):
    """RSI(14) crosses above 50 → BUY, crosses below 50 → SELL."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, rsi_period: int = 14, rsi_threshold: float = 50.0, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._n_rsi = rsi_period
        self._thr = rsi_threshold
        self._rsi_pc: float | None = None
        self._avg_g: float | None = None
        self._avg_l: float | None = None
        self._rsi: float | None = None
        self._prev_rsi: float | None = None
        self._buf: list[tuple[float, float]] = []

    def _rsi_from_avgs(self) -> float:
        if self._avg_l == 0:
            return 100.0
        return 100.0 - 100.0 / (1.0 + self._avg_g / self._avg_l)  # type: ignore[operator]

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        if self._rsi_pc is None:
            self._rsi_pc = c
            return
        delta = c - self._rsi_pc
        self._rsi_pc = c
        g, l = max(0.0, delta), max(0.0, -delta)
        self._prev_rsi = self._rsi
        n = self._n_rsi
        if self._avg_g is None:
            self._buf.append((g, l))
            if len(self._buf) >= n:
                self._avg_g = sum(x for x, _ in self._buf) / n
                self._avg_l = sum(x for _, x in self._buf) / n
                self._rsi = self._rsi_from_avgs()
        else:
            self._avg_g = (self._avg_g * (n - 1) + g) / n
            self._avg_l = (self._avg_l * (n - 1) + l) / n
            self._rsi = self._rsi_from_avgs()

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._prev_rsi is None or self._rsi is None:
            return None
        if self._prev_rsi < self._thr <= self._rsi:
            return Side.BUY
        if self._prev_rsi > self._thr >= self._rsi:
            return Side.SELL
        return None


# ── 5. MACD Crossover ─────────────────────────────────────────────────────────

class MACDCrossoverAdapter(BaseH1Adapter):
    """MACD(12, 26, 9) line crosses its signal line."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, fast: int = 12, slow: int = 26, signal_period: int = 9, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._af = 2.0 / (fast + 1)
        self._as = 2.0 / (slow + 1)
        self._sg = 2.0 / (signal_period + 1)
        self._ef: float | None = None
        self._es: float | None = None
        self._macd: float | None = None
        self._sig: float | None = None
        self._prev_macd: float | None = None
        self._prev_sig: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        self._ef = c if self._ef is None else self._af * c + (1 - self._af) * self._ef
        self._es = c if self._es is None else self._as * c + (1 - self._as) * self._es
        macd = self._ef - self._es  # type: ignore[operator]
        self._prev_macd = self._macd
        self._macd = macd
        self._prev_sig = self._sig
        self._sig = macd if self._sig is None else self._sg * macd + (1 - self._sg) * self._sig

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._prev_macd is None or self._prev_sig is None:
            return None
        if self._macd is None or self._sig is None:
            return None
        pm, ps = self._prev_macd, self._prev_sig
        m, s = self._macd, self._sig
        if pm <= ps and m > s:
            return Side.BUY
        if pm >= ps and m < s:
            return Side.SELL
        return None


# ── 6. Keltner Channel Breakout ───────────────────────────────────────────────

class KeltnerBreakoutAdapter(BaseH1Adapter):
    """Close breaks outside EMA(20) ± kelt_mult × ATR(10) Keltner bands."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, ema_period: int = 20, kelt_period: int = 10, kelt_mult: float = 2.0,
                 **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._ea = 2.0 / (ema_period + 1)
        self._n_k = kelt_period
        self._km = kelt_mult
        self._ema: float | None = None
        self._kpc: float | None = None
        self._katr: float | None = None
        self._upper: float | None = None
        self._lower: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)
        self._ema = c if self._ema is None else self._ea * c + (1 - self._ea) * self._ema
        tr = (h - l) if self._kpc is None else max(h - l, abs(h - self._kpc), abs(l - self._kpc))
        self._kpc = c
        self._katr = self._w(self._n_k, self._katr, tr)
        if self._ema is not None and self._katr is not None:
            self._upper = self._ema + self._km * self._katr
            self._lower = self._ema - self._km * self._katr

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._upper is None or self._lower is None:
            return None
        c = float(bar.close.value)
        if c > self._upper:
            return Side.BUY
        if c < self._lower:
            return Side.SELL
        return None


# ── 7. Chandelier Exit ────────────────────────────────────────────────────────

class ChandelierExitAdapter(BaseH1Adapter):
    """Chandelier Exit(22, 3.0): ratcheting ATR stop — signal on trend flip."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 22, mult: float = 3.0, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._n_ce = period
        self._mult = mult
        self._ce_pc: float | None = None
        self._ce_atr: float | None = None
        self._highs: deque[float] = deque(maxlen=period)
        self._lows: deque[float] = deque(maxlen=period)
        self._stop_long: float | None = None
        self._stop_short: float | None = None
        self._trend: int | None = None
        self._prev_trend: int | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)
        tr = (h - l) if self._ce_pc is None else max(h - l, abs(h - self._ce_pc), abs(l - self._ce_pc))
        self._ce_pc = c
        self._ce_atr = self._w(self._n_ce, self._ce_atr, tr)
        self._highs.append(h)
        self._lows.append(l)

        if len(self._highs) < self._n_ce or self._ce_atr is None:
            return

        hh = max(self._highs)
        ll = min(self._lows)
        new_long = hh - self._mult * self._ce_atr
        new_short = ll + self._mult * self._ce_atr
        self._prev_trend = self._trend

        if self._trend is None:
            self._trend = 1 if c >= (hh + ll) / 2 else -1
            self._stop_long = new_long
            self._stop_short = new_short
            return

        if self._trend == 1:
            sl = max(new_long, self._stop_long or 0.0)
            self._stop_long = sl
            self._stop_short = new_short
            if c < sl:
                self._trend = -1
        else:
            ss = min(new_short, self._stop_short or float("inf"))
            self._stop_short = ss
            self._stop_long = new_long
            if c > ss:
                self._trend = 1

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._prev_trend is None or self._trend is None:
            return None
        if self._prev_trend == -1 and self._trend == 1:
            return Side.BUY
        if self._prev_trend == 1 and self._trend == -1:
            return Side.SELL
        return None


# ── 8. Triple EMA Alignment ───────────────────────────────────────────────────

class TripleEMAAdapter(BaseH1Adapter):
    """EMA5 > EMA13 > EMA21 fully aligned bull → BUY on first alignment."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, fast: int = 5, mid: int = 13, slow: int = 21, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._af = 2.0 / (fast + 1)
        self._am = 2.0 / (mid + 1)
        self._as = 2.0 / (slow + 1)
        self._ef: float | None = None
        self._em: float | None = None
        self._es: float | None = None
        self._prev_align: int | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        self._ef = c if self._ef is None else self._af * c + (1 - self._af) * self._ef
        self._em = c if self._em is None else self._am * c + (1 - self._am) * self._em
        self._es = c if self._es is None else self._as * c + (1 - self._as) * self._es

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._ef is None or self._em is None or self._es is None:
            return None
        prev = self._prev_align
        if self._ef > self._em > self._es:
            cur = 1
        elif self._ef < self._em < self._es:
            cur = -1
        else:
            cur = 0
        self._prev_align = cur
        if prev is None:
            return None
        if prev != 1 and cur == 1:
            return Side.BUY
        if prev != -1 and cur == -1:
            return Side.SELL
        return None


# ── 9. Dual ROC Momentum ──────────────────────────────────────────────────────

class MomentumROCAdapter(BaseH1Adapter):
    """Fast ROC(10) and slow ROC(50) must both agree on direction for entry."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, fast_period: int = 10, slow_period: int = 50,
                 fast_thr: float = 0.3, slow_thr: float = 0.1, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._fp = fast_period
        self._sp = slow_period
        self._ft = fast_thr
        self._st = slow_thr
        self._cls: deque[float] = deque(maxlen=slow_period + 1)

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        self._cls.append(float(bar.close.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if len(self._cls) < self._sp + 1:
            return None
        cls = list(self._cls)
        c = cls[-1]
        fb = cls[-(self._fp + 1)]
        sb = cls[0]
        rf = (c - fb) / fb * 100 if fb > 0 else 0.0
        rs = (c - sb) / sb * 100 if sb > 0 else 0.0
        if rf > self._ft and rs > self._st:
            return Side.BUY
        if rf < -self._ft and rs < -self._st:
            return Side.SELL
        return None


# ── 10. Swing Momentum ────────────────────────────────────────────────────────

class SwingMomentumAdapter(BaseH1Adapter):
    """Close breaks prior N-bar swing AND is above/below EMA(50) for bias."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, swing_period: int = 10, ema_period: int = 50, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._sw = swing_period
        self._ea = 2.0 / (ema_period + 1)
        self._ema: float | None = None
        self._sh: deque[float] = deque(maxlen=swing_period)
        self._sl_: deque[float] = deque(maxlen=swing_period)
        self._prev_sh: float | None = None
        self._prev_sl: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        self._ema = c if self._ema is None else self._ea * c + (1 - self._ea) * self._ema
        if len(self._sh) == self._sw:
            self._prev_sh = max(self._sh)
            self._prev_sl = min(self._sl_)
        self._sh.append(float(bar.high.value))
        self._sl_.append(float(bar.low.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._prev_sh is None or self._prev_sl is None or self._ema is None:
            return None
        c = float(bar.close.value)
        if c > self._prev_sh and c > self._ema:
            return Side.BUY
        if c < self._prev_sl and c < self._ema:
            return Side.SELL
        return None


# ── 11. London Session Breakout (standalone) ──────────────────────────────────

class LondonBreakoutAdapter:
    """London open breakout: range 03-07 UTC, trade 07-10 UTC, one per day.

    ATR(14) Wilder for SL/TP — same parameters as all other tournament strategies.
    """

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        lot_size: Quantity | None = None,
        range_start_hour: int = 3,
        range_end_hour: int = 7,
        trade_end_hour: int = 10,
        stop_atr_mult: float = 2.0,
        rr_ratio: float = 2.0,
        warmup_bars: int = 60,
    ) -> None:
        self._instrument = instrument
        self._sid = strategy_id
        self._lot_size = lot_size or Quantity(Decimal("0.01"))
        self._rs = range_start_hour
        self._re = range_end_hour
        self._te = trade_end_hour
        self._sm = Decimal(str(stop_atr_mult))
        self._rr = Decimal(str(rr_ratio))
        self._warmup = warmup_bars
        self._n_atr = 14

        self._bar_count = 0
        self._pc: float | None = None
        self._atr: float | None = None
        self._cur_day: object = None
        self._rng_h: float | None = None
        self._rng_l: float | None = None
        self._traded = False

    def _w(self, prev: float | None, val: float) -> float:
        n = self._n_atr
        return val if prev is None else prev * (n - 1) / n + val / n

    def on_bar(self, bar: VktBar) -> Signal | None:
        self._bar_count += 1
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)

        tr = (h - l) if self._pc is None else max(h - l, abs(h - self._pc), abs(l - self._pc))
        self._pc = c
        self._atr = self._w(self._atr, tr)

        if self._bar_count < self._warmup or self._atr is None:
            return None

        dt = bar.timestamp.value
        today = dt.date()
        hour = dt.hour

        if today != self._cur_day:
            self._cur_day = today
            self._rng_h = self._rng_l = None
            self._traded = False

        if self._rs <= hour < self._re:
            if self._rng_h is None:
                self._rng_h, self._rng_l = h, l
            else:
                self._rng_h = max(self._rng_h, h)
                self._rng_l = min(self._rng_l, l)  # type: ignore[type-var]
            return None

        if self._re <= hour < self._te and not self._traded and self._rng_h is not None:
            side: Side | None = None
            if c > self._rng_h:
                side = Side.BUY
            elif self._rng_l is not None and c < self._rng_l:
                side = Side.SELL
            if side is None:
                return None

            self._traded = True
            atr_d = Decimal(str(round(self._atr, 5)))
            sl_d = atr_d * self._sm
            tp_d = sl_d * self._rr
            close_d = bar.close.value
            sl_price = close_d - sl_d if side is Side.BUY else close_d + sl_d
            tp_price = close_d + tp_d if side is Side.BUY else close_d - tp_d

            return Signal(
                instrument=self._instrument,
                side=side,
                strategy_instance_id=self._sid,
                timestamp=bar.timestamp,
                requested_size=self._lot_size,
                sl_price=sl_price,
                tp_price=tp_price,
            )

        return None


# ── 12. CCI Breakout ──────────────────────────────────────────────────────────

class CCIBreakoutAdapter(BaseH1Adapter):
    """CCI(period) > +100 → BUY, < -100 → SELL (momentum breakout)."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 20, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._period = period
        self._tp_hist: deque[float] = deque(maxlen=period)
        self._cci: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        tp = (float(bar.high.value) + float(bar.low.value) + float(bar.close.value)) / 3.0
        self._tp_hist.append(tp)
        if len(self._tp_hist) < self._period:
            self._cci = None
            return
        tp_list = list(self._tp_hist)
        sma = sum(tp_list) / self._period
        mean_dev = sum(abs(x - sma) for x in tp_list) / self._period
        self._cci = (tp - sma) / (0.015 * mean_dev) if mean_dev > 0 else 0.0

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._cci is None:
            return None
        if self._cci > 100.0:
            return Side.BUY
        if self._cci < -100.0:
            return Side.SELL
        return None


# ── 13. Parabolic SAR ─────────────────────────────────────────────────────────

class ParabolicSARAdapter(BaseH1Adapter):
    """SAR flip from above-price to below-price → BUY; opposite → SELL."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, af_start: float = 0.02, af_max: float = 0.20, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._af_start = af_start
        self._af_max = af_max
        self._sar: float | None = None
        self._ep: float | None = None
        self._af: float = af_start
        self._bull: bool = True
        self._prev_high: float | None = None
        self._prev_low: float | None = None
        self._signal: Side | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        h = float(bar.high.value)
        l = float(bar.low.value)
        self._signal = None

        if self._sar is None:
            self._sar = l
            self._ep = h
            self._bull = True
            self._prev_high = h
            self._prev_low = l
            return

        ph, pl = self._prev_high, self._prev_low
        sar_prev = self._sar

        if self._bull:
            new_sar = sar_prev + self._af * (self._ep - sar_prev)
            new_sar = min(new_sar, pl, ph)   # type: ignore[arg-type]
            if l < new_sar:
                self._bull = False
                self._sar = self._ep
                self._ep = l
                self._af = self._af_start
                self._signal = Side.SELL
            else:
                self._sar = new_sar
                if h > self._ep:   # type: ignore[operator]
                    self._ep = h
                    self._af = min(self._af + self._af_start, self._af_max)
        else:
            new_sar = sar_prev + self._af * (self._ep - sar_prev)
            new_sar = max(new_sar, ph, h)   # type: ignore[arg-type]
            if h > new_sar:
                self._bull = True
                self._sar = self._ep
                self._ep = h
                self._af = self._af_start
                self._signal = Side.BUY
            else:
                self._sar = new_sar
                if l < self._ep:   # type: ignore[operator]
                    self._ep = l
                    self._af = min(self._af + self._af_start, self._af_max)

        self._prev_high = h
        self._prev_low = l

    def _check_entry(self, bar: VktBar) -> Side | None:
        return self._signal


# ── 14. Dual SMA Crossover ────────────────────────────────────────────────────

class DualSMAAdapter(BaseH1Adapter):
    """SMA(fast) crosses SMA(slow) → BUY/SELL."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, fast: int = 10, slow: int = 50, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._fast = fast
        self._slow = slow
        self._closes: deque[float] = deque(maxlen=slow)
        self._prev_fast: float | None = None
        self._prev_slow: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        self._closes.append(float(bar.close.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if len(self._closes) < self._slow:
            return None
        cls = list(self._closes)
        sma_fast = sum(cls[-self._fast:]) / self._fast
        sma_slow = sum(cls) / self._slow

        prev_f = self._prev_fast
        prev_s = self._prev_slow
        self._prev_fast = sma_fast
        self._prev_slow = sma_slow

        if prev_f is None or prev_s is None:
            return None
        if prev_f <= prev_s and sma_fast > sma_slow:
            return Side.BUY
        if prev_f >= prev_s and sma_fast < sma_slow:
            return Side.SELL
        return None


# ── 15. Heikin-Ashi Color Change ──────────────────────────────────────────────

class HeikinAshiAdapter(BaseH1Adapter):
    """2 consecutive Heikin-Ashi candles of the same color after a reversal."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, confirm_bars: int = 2, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._confirm = confirm_bars
        self._ha_open: float | None = None
        self._ha_close_prev: float | None = None
        self._streak: int = 0

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        o = float(bar.open.value)
        h = float(bar.high.value)
        l = float(bar.low.value)
        c = float(bar.close.value)

        ha_close = (o + h + l + c) / 4.0
        if self._ha_open is None:
            ha_open = (o + c) / 2.0
        else:
            ha_open = (self._ha_open + self._ha_close_prev) / 2.0   # type: ignore[operator]

        self._ha_open = ha_open
        self._ha_close_prev = ha_close

        if ha_close > ha_open:
            self._streak = self._streak + 1 if self._streak > 0 else 1
        else:
            self._streak = self._streak - 1 if self._streak < 0 else -1

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._streak == self._confirm:
            return Side.BUY
        if self._streak == -self._confirm:
            return Side.SELL
        return None


# ── 16. Williams %R ───────────────────────────────────────────────────────────

class WilliamsPctRAdapter(BaseH1Adapter):
    """Williams %R exit from oversold (<-80) / overbought (>-20) zones."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 14, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._period = period
        self._highs: deque[float] = deque(maxlen=period)
        self._lows: deque[float] = deque(maxlen=period)
        self._prev_close_val: float | None = None   # previous bar's close
        self._prev_wr: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        # Compute WR on the still-unflushed queue (previous bar's state)
        if len(self._highs) >= self._period and self._prev_close_val is not None:
            hh = max(self._highs)
            ll = min(self._lows)
            rng = hh - ll
            self._prev_wr = (-100.0 * (hh - self._prev_close_val) / rng) if rng > 0 else None
        else:
            self._prev_wr = None
        # Now enqueue current bar
        self._prev_close_val = float(bar.close.value)
        self._highs.append(float(bar.high.value))
        self._lows.append(float(bar.low.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if len(self._highs) < self._period or self._prev_wr is None:
            return None
        hh = max(self._highs)
        ll = min(self._lows)
        rng = hh - ll
        if rng == 0:
            return None
        wr = -100.0 * (hh - float(bar.close.value)) / rng
        prev = self._prev_wr
        if prev <= -80.0 and wr > -80.0:
            return Side.BUY
        if prev >= -20.0 and wr < -20.0:
            return Side.SELL
        return None


# ── 17. Price Channel HL Breakout ─────────────────────────────────────────────

class PriceChannelHLAdapter(BaseH1Adapter):
    """Bar high breaks above prior N-bar high → BUY; bar low breaks below → SELL."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, period: int = 20, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._period = period
        self._highs: deque[float] = deque(maxlen=period)
        self._lows: deque[float] = deque(maxlen=period)
        self._ch_high: float | None = None
        self._ch_low: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        if len(self._highs) == self._period:
            self._ch_high = max(self._highs)
            self._ch_low = min(self._lows)
        self._highs.append(float(bar.high.value))
        self._lows.append(float(bar.low.value))

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._ch_high is None or self._ch_low is None:
            return None
        if float(bar.high.value) > self._ch_high:
            return Side.BUY
        if float(bar.low.value) < self._ch_low:
            return Side.SELL
        return None


# ── 18. ATR Mean Reversion ────────────────────────────────────────────────────

class ATRMeanReversionAdapter(BaseH1Adapter):
    """Counter-trend: price > EMA50 + dev_mult×ATR → SELL; below → BUY."""

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, ema_period: int = 50, dev_mult: float = 1.5, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._ema_period = ema_period
        self._dev_mult = dev_mult
        self._ema: float | None = None

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        n = self._ema_period
        self._ema = c if self._ema is None else self._ema * (n - 1) / n + c / n

    def _check_entry(self, bar: VktBar) -> Side | None:
        if self._ema is None or self._atr is None:
            return None
        c = float(bar.close.value)
        band = self._dev_mult * self._atr
        if c > self._ema + band:
            return Side.SELL
        if c < self._ema - band:
            return Side.BUY
        return None


# ── 19. Momentum Pullback ─────────────────────────────────────────────────────

class MomentumPullbackAdapter(BaseH1Adapter):
    """EMA50 defines trend; EMA8 pullback re-entry within that trend.

    BUY:  uptrend (close > EMA50), prev close <= EMA8 (pullback touch), current close > EMA8
    SELL: downtrend (close < EMA50), prev close >= EMA8 (bounce touch), current close < EMA8
    """

    def __init__(self, instrument: Instrument, strategy_id: StrategyInstanceId,
                 *, fast: int = 8, slow: int = 50, **kwargs) -> None:
        super().__init__(instrument, strategy_id, **kwargs)
        self._fast = fast
        self._slow = slow
        self._ema_fast: float | None = None
        self._ema_slow: float | None = None
        self._prev_close_val: float | None = None   # previous bar's close
        self._prev_ef_val: float | None = None      # EMA8 as of previous bar

    def _update_indicators(self, bar: VktBar, atr: float) -> None:
        c = float(bar.close.value)
        nf, ns = self._fast, self._slow
        # Save previous bar's state before updating
        self._prev_close_val = c if self._prev_close_val is None else self._prev_close_val
        self._prev_ef_val = self._ema_fast
        # Update EMAs
        self._ema_fast = c if self._ema_fast is None else self._ema_fast * (nf - 1) / nf + c / nf
        self._ema_slow = c if self._ema_slow is None else self._ema_slow * (ns - 1) / ns + c / ns
        # Now advance _prev_close_val to current bar for next call
        self._prev_close_val = c

    def _check_entry(self, bar: VktBar) -> Side | None:
        if (self._ema_fast is None or self._ema_slow is None
                or self._prev_close_val is None or self._prev_ef_val is None):
            return None
        c = float(bar.close.value)
        ef, es = self._ema_fast, self._ema_slow
        prev_c = self._prev_close_val
        prev_ef = self._prev_ef_val
        # Uptrend: prev close was at or below EMA8 (pullback), current close bounced above EMA8
        if c > es and prev_c <= prev_ef and c > ef:
            return Side.BUY
        # Downtrend: prev close was at or above EMA8 (bounce), current close dropped below EMA8
        if c < es and prev_c >= prev_ef and c < ef:
            return Side.SELL
        return None
