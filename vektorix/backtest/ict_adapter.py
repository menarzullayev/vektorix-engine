"""ICTScalperAdapter — bridges ICTScalper (legacy-trade) to StrategyProtocol (BT-2).

Boundary notes:
  float|Decimal  VektoriX Bar.close.value (Decimal) → float() at _to_ict_bar().
                 ICT Signal.entry_price (float) is NOT used — BacktestRunner fills
                 at bar.close.value via set_fill_price() regardless (S1).
  Timeframe      Both enums share M1/M5/M15/H1/H4/D1/W1 string values; M30
                 exists only in VektoriX and is silently skipped.
  Bar.time       VektoriX Timestamp.value (UTC datetime) → ICT Bar.time (datetime).
                 Killzone evaluation receives this datetime directly; Clock.now_utc()
                 is never called during backtest (killzone check uses passed now_utc).

BT-2 simplifications (in scope):
  S1: Entry price = bar.close, not ICT signal.entry_price.
  S2: SL/TP from ICT signal not wired into BacktestRunner (BT-3 scope).
  S3: Evaluation at each driver bar close; no intra-bar tick-level tap detection.
  S4: Consecutive same-side signals suppressed (flat-first rule, same as BT-1).
"""

from __future__ import annotations

import bisect
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

# ── external: legacy scalp package (untyped; no pip wheel needed) ─────────────
_LEGACY_SRC = str(Path(__file__).resolve().parents[2] / "legacy-trade" / "src")
if _LEGACY_SRC not in sys.path:
    sys.path.insert(0, _LEGACY_SRC)

from scalp.config.models import (  # type: ignore[import-untyped]
    ConfluenceConfig,
    FvgConfig,
    KillzoneWindow,
    LiquidityConfig,
    MarketStructureConfig,
    OrderBlocksConfig,
    SilverBulletWindow,
    StoreCapacityConfig,
    StrategyConfig,
    SwingDetectionConfig,
    VolatilityConfig,
)
from scalp.core.clock import Clock  # type: ignore[import-untyped]
from scalp.core.events import Bar as IctBar  # type: ignore[import-untyped]
from scalp.core.events import Timeframe as IctTimeframe  # type: ignore[import-untyped]
from scalp.data.store import MultiTimeframeStore  # type: ignore[import-untyped]
from scalp.strategy.ict_scalper import ICTScalper  # type: ignore[import-untyped]
from scalp.strategy.signal import SignalDirection, SignalTier  # type: ignore[import-untyped]

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar as VktBar
from vektorix.ports.market_data import Timeframe as VktTimeframe

# ICT supports M1/M5/M15/H1/H4/D1/W1 — VektoriX adds M30 which must be skipped
_ICT_TF_VALUES: frozenset[str] = frozenset(tf.value for tf in IctTimeframe)

# Rolling-window caps fed to _slice_to_capped.  These are deliberately smaller
# than StoreCapacityConfig defaults: detect_structure_events() is O(n × swings)
# so keeping n small (recent context only) makes per-bar cost O(1) overall.
# ICT needs: M5 ≥ 50 (warmup), ~100 bars for recent OBs/FVGs.  200 is generous.
_STORE_CAP: dict[str, int] = {
    "W1": 26, "D1": 50, "H4": 90, "H1": 168, "M15": 300, "M5": 200, "M1": 200,
}

# SignalTier rank: higher = better (used for "best tier" selection)
_TIER_RANK: dict[Any, int] = {
    SignalTier.DIAMOND: 4,
    SignalTier.GOLD: 3,
    SignalTier.SILVER: 2,
    SignalTier.BRONZE: 1,
}


# ── bar conversion ────────────────────────────────────────────────────────────

def _to_ict_bar(bar: VktBar) -> Any:
    """Convert VektoriX Bar → ICT Bar. float() boundary is HERE, not deeper."""
    return IctBar(
        time=bar.timestamp.value,
        open=float(bar.open.value),
        high=float(bar.high.value),
        low=float(bar.low.value),
        close=float(bar.close.value),
        tick_volume=int(bar.volume),
    )


def _slice_to(times: list[datetime], bars: list[Any], cutoff: datetime) -> list[Any]:
    """O(log n) slice using pre-computed time list (bisect on cached list)."""
    idx = bisect.bisect_right(times, cutoff)
    return bars[:idx]


def _slice_to_capped(times: list[datetime], bars: list[Any], cutoff: datetime, cap: int) -> list[Any]:
    """O(log n) slice returning at most `cap` bars ending at cutoff.

    Creates a slice of at most `cap` elements directly — avoids building a full
    history list that the store deque would truncate anyway.
    """
    idx = bisect.bisect_right(times, cutoff)
    return bars[max(0, idx - cap):idx]


# ── default config ────────────────────────────────────────────────────────────

def default_ict_config() -> Any:
    """Standard ICT parameters for XAUUSD backtest (no ML, no news filter)."""
    return StrategyConfig(
        symbol="XAUUSD",
        swing_detection=SwingDetectionConfig(
            fractal_n_short=2,
            fractal_n_medium=3,
            fractal_n_long=5,
            magnitude_atr_multiple=0.3,
        ),
        market_structure=MarketStructureConfig(
            bos_confirmation="close",
            mss_displacement_atr_multiple=1.5,
        ),
        order_blocks=OrderBlocksConfig(
            displacement_body_multiple=1.5,
            require_fvg_attached=False,
            require_volume_spike=False,
        ),
        fvg=FvgConfig(min_size_atr_multiple=0.3),
        liquidity=LiquidityConfig(
            equal_high_tolerance_atr_multiple=0.1,
            sweep_wick_atr_multiple=0.15,
            sweep_retracement_pct=0.6,
        ),
        volatility=VolatilityConfig(fallback_atr_period=14),
        confluence=ConfluenceConfig(
            diamond_threshold=25,
            gold_threshold=22,
            silver_threshold=19,
            layers={
                "htf_bias": 4,
                "poi_quality": 4,
                "liquidity": 5,
                "structure": 3,
                "stack": 4,
                "killzone": 2,
                "flow": 2,
                "judas": 1,
            },
        ),
        killzones={
            "London": KillzoneWindow(
                start="07:00", end="10:00", tz="UTC", tradable=True, priority="primary"
            ),
            "NY": KillzoneWindow(
                start="13:00", end="16:30", tz="UTC", tradable=True, priority="primary"
            ),
            "LondonNY": KillzoneWindow(
                start="12:00", end="14:00", tz="UTC", tradable=True, priority="highest"
            ),
        },
        silver_bullet_windows=[
            SilverBulletWindow(start="03:00", end="04:00", tz="UTC"),
            SilverBulletWindow(start="10:00", end="11:00", tz="UTC"),
            SilverBulletWindow(start="15:00", end="16:00", tz="UTC"),
        ],
    )


# ── resolver duck-type ────────────────────────────────────────────────────────

class _SymbolRounder:
    """Minimal SymbolResolver duck-type: rounds XAUUSD to 2 decimal places."""

    def round_price(self, symbol: str, price: float) -> float:
        return round(price, 2)


# ── adapter ───────────────────────────────────────────────────────────────────

class ICTScalperAdapter:
    """StrategyProtocol impl wrapping ICTScalper for BT-2 historical replay.

    Pre-loads all TF bars at init. On each driver bar, builds a deterministic
    MultiTimeframeStore view (sliced to bar.timestamp) and evaluates ICT taps.
    """

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        ict_bars: dict[VktTimeframe, list[VktBar]],
        *,
        lot_size: Quantity | None = None,
        config: Any | None = None,
        min_tier: Any = None,
        max_active_pois: int = 100,
        debug: bool = False,
    ) -> None:
        self._instrument = instrument
        self._sid = strategy_id
        self._lot_size = lot_size or Quantity(Decimal("0.01"))
        _effective_min_tier = min_tier if min_tier is not None else SignalTier.SILVER
        self._min_tier_rank: int = _TIER_RANK[_effective_min_tier]

        cfg = config or default_ict_config()

        # Convert VktBars → IctBars per TF (once at init; sort by time for bisect)
        self._ict_bars: dict[Any, list[Any]] = {}
        for vkt_tf, vkt_bars in ict_bars.items():
            if vkt_tf.value not in _ICT_TF_VALUES:
                continue  # M30 not in ICT — skip
            ict_tf = IctTimeframe(vkt_tf.value)
            converted = [_to_ict_bar(b) for b in vkt_bars]
            converted.sort(key=lambda b: b.time)
            self._ict_bars[ict_tf] = converted

        self._capacity = StoreCapacityConfig()
        self._ict: Any = ICTScalper(
            cfg=cfg,
            clock=Clock(),
            resolver=_SymbolRounder(),
            sl_target_usd=3.5,
            sl_floor_usd=2.0,
            sl_ceiling_usd=5.0,
            tp_targets_usd=[5.0, 10.0, 15.0, 20.0, 25.0],
        )
        # Pre-compute timestamp lists once — avoids O(n²) list rebuild in on_bar
        self._ict_bar_times: dict[Any, list[datetime]] = {
            tf: [b.time for b in bars]
            for tf, bars in self._ict_bars.items()
        }

        # Replace POI tracker with caller-specified capacity.  Default 100 is
        # ~20× smaller than ICTScalper's hardcoded 2000, cutting check_taps
        # iteration and _evaluate_for_poi calls proportionally.
        from scalp.strategy.poi_tracker import POITracker  # type: ignore[import-untyped]
        self._ict._poi_tracker = POITracker(  # type: ignore[attr-defined]
            per_poi_cooldown_minutes=10, max_active_pois=max_active_pois
        )

        self._last_side: Side | None = None
        self._debug = debug
        self._dbg_bars_total = 0
        self._dbg_bars_cold = 0
        self._dbg_bars_warm_no_signal = 0
        self._dbg_bars_warm_signal = 0

        # If M1 data wasn't provided, disable M1 requirement — historical MT5
        # terminals typically don't retain multi-year M1 history.
        if IctTimeframe("M1") not in self._ict_bars:
            self._ict._use_m1_pois = False  # type: ignore[attr-defined]

            def _is_warm_no_m1(self_: Any, store: Any) -> bool:
                return (
                    len(store.get(IctTimeframe("M15"))) >= 50
                    and len(store.get(IctTimeframe("M5"))) >= 50
                    and len(store.get(IctTimeframe("H1"))) >= 20
                    and len(store.get(IctTimeframe("H4"))) >= 20
                )

            import types
            self._ict._is_warm = types.MethodType(_is_warm_no_m1, self._ict)  # type: ignore[method-assign]

    def signal_funnel(self) -> dict[str, Any]:
        """Debug stats: how many bars passed each evaluation gate."""
        total = self._dbg_bars_total
        cold = self._dbg_bars_cold
        warm = total - cold
        return {
            "bars_total": total,
            "bars_cold": cold,
            "bars_warm": warm,
            "bars_warm_no_signal": self._dbg_bars_warm_no_signal,
            "bars_warm_with_signal": self._dbg_bars_warm_signal,
            "ict_reject_counts": self._ict.get_reject_counts(),
        }

    def on_bar(self, bar: VktBar) -> Signal | None:
        now_utc: datetime = bar.timestamp.value
        current_price: float = float(bar.close.value)  # Decimal → float boundary

        # Build deterministic store view: each TF sliced to now_utc (O(log n))
        # _slice_to_capped produces at most cap elements directly — no large
        # intermediate list that the deque would truncate anyway.
        store: Any = MultiTimeframeStore(self._capacity)
        for ict_tf, bars in self._ict_bars.items():
            cap = _STORE_CAP.get(ict_tf.value, 3000)
            sliced = _slice_to_capped(self._ict_bar_times[ict_tf], bars, now_utc, cap)
            if sliced:
                store.replace(ict_tf, sliced)

        _warm = False
        if self._debug:
            self._dbg_bars_total += 1
            _warm = self._ict._is_warm(store)  # type: ignore[attr-defined]
            if not _warm:
                self._dbg_bars_cold += 1

        self._ict.update_pois(store, now_utc)
        ict_signals: list[Any] = self._ict.evaluate_all_taps(store, current_price, now_utc)

        if self._debug:
            if ict_signals:
                self._dbg_bars_warm_signal += 1
            elif _warm:
                self._dbg_bars_warm_no_signal += 1

        if not ict_signals:
            return None

        # Pick highest-tier signal from all concurrent taps
        tier_order: list[Any] = [
            SignalTier.DIAMOND, SignalTier.GOLD, SignalTier.SILVER, SignalTier.BRONZE
        ]
        best: Any = min(ict_signals, key=lambda s: tier_order.index(s.tier))

        if _TIER_RANK[best.tier] < self._min_tier_rank:
            return None

        side = Side.BUY if best.direction == SignalDirection.LONG else Side.SELL
        if side == self._last_side:
            return None  # suppress consecutive same-direction (S4)

        self._last_side = side
        return Signal(
            instrument=self._instrument,
            side=side,
            strategy_instance_id=self._sid,
            timestamp=bar.timestamp,
            requested_size=self._lot_size,
        )
