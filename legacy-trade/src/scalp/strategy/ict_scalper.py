from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import StrategyConfig
from scalp.core.clock import Clock
from scalp.core.events import Bar, Timeframe
from scalp.data.store import MultiTimeframeStore
from scalp.monitoring.logger import get_logger
from scalp.strategy.confluence import ConfluenceScorer
from scalp.strategy.ict.asian_range import (
    compute_asian_range,
    detect_judas_swing,
)
from scalp.strategy.ict.fvg import find_fvgs
from scalp.strategy.ict.htf_liquidity import collect_all_levels
from scalp.strategy.ict.inducement import check_inducement
from scalp.strategy.ict.killzones import KillzoneStatus, evaluate_killzones
from scalp.strategy.ict.liquidity import (
    detect_liquidity_levels,
    detect_sweeps,
    recent_sweep,
)
from scalp.strategy.ict.order_blocks import find_order_blocks
from scalp.strategy.ict.premium_discount import (
    Zone,
    classify_price_zone,
    latest_dealing_range,
)
from scalp.strategy.ict.structure import (
    StructureEventType,
    StructurePoint,
    atr_simple,
    current_bias,
    detect_structure_events,
    find_swings,
)
from scalp.strategy.first_pullback import check_first_pullback
from scalp.strategy.ict.sweep_reclaim import detect_sweep_reclaim, latest_sweep_reclaim
from scalp.strategy.ict.breaker import detect_breaker_blocks
from scalp.strategy.ict.ifvg import detect_inverse_fvgs
from scalp.strategy.order_flow import estimate_order_flow, flow_aligned_with_direction
from scalp.strategy.poi_stacking import analyze_poi_stack
from scalp.strategy.poi_tracker import POIKind, POITracker, TrackedPOI
from scalp.strategy.quality_filters import poi_freshness
from scalp.strategy.signal import Signal, SignalDirection, SignalTier

_log = get_logger("strategy")


class ICTScalper:
    def __init__(
        self,
        cfg: StrategyConfig,
        clock: Clock,
        resolver: SymbolResolver,
        sl_target_usd: float,
        sl_floor_usd: float,
        sl_ceiling_usd: float,
        tp_targets_usd: list[float],
    ) -> None:
        self._cfg = cfg
        self._clock = clock
        self._resolver = resolver
        self._sl_target = sl_target_usd
        self._sl_floor = sl_floor_usd
        self._sl_ceiling = sl_ceiling_usd
        self._tp_targets = tp_targets_usd
        self._scorer = ConfluenceScorer(cfg.confluence)
        self._cached_m5: list[Bar] = []
        self._cached_m1: list[Bar] = []
        self._scalp_mode: bool = True
        self._use_m1_pois: bool = True
        self._poi_tracker = POITracker(per_poi_cooldown_minutes=10, max_active_pois=2000)
        self._reject_counts: dict[str, int] = {}

    def reset_reject_counts(self) -> None:
        self._reject_counts.clear()

    def get_reject_counts(self) -> dict[str, int]:
        return dict(self._reject_counts)

    def _bump_reject(self, reason: str) -> None:
        self._reject_counts[reason] = self._reject_counts.get(reason, 0) + 1

    @property
    def poi_tracker(self) -> POITracker:
        return self._poi_tracker

    def update_pois(self, store: MultiTimeframeStore, now_utc: datetime) -> None:
        for tf in [Timeframe.M15, Timeframe.M5]:
            self._refresh_pois_for_tf(store, tf)
        if self._use_m1_pois:
            self._refresh_pois_for_tf(store, Timeframe.M1)
        self._poi_tracker.prune(now_utc)

    def _refresh_pois_for_tf(self, store: MultiTimeframeStore, tf: Timeframe) -> None:
        bars = store.get(tf)
        if len(bars) < 50:
            return
        atr = atr_simple(bars, self._cfg.volatility.fallback_atr_period)
        if atr <= 0:
            return
        swing_min = self._cfg.swing_detection.magnitude_atr_multiple * atr
        n_fractal = (
            self._cfg.swing_detection.fractal_n_long
            if tf in (Timeframe.H1, Timeframe.H4)
            else self._cfg.swing_detection.fractal_n_medium
        )
        swings = find_swings(bars, n=n_fractal, magnitude_filter=swing_min)
        events = detect_structure_events(
            bars,
            swings,
            displacement_threshold=self._cfg.market_structure.mss_displacement_atr_multiple
            * atr,
        )
        obs = find_order_blocks(
            bars,
            events,
            displacement_multiple=self._cfg.order_blocks.displacement_body_multiple,
            require_fvg=self._cfg.order_blocks.require_fvg_attached,
        )
        fvgs = find_fvgs(bars, min_size=self._cfg.fvg.min_size_atr_multiple * atr)
        ifvgs = detect_inverse_fvgs(bars, fvgs)
        breakers = detect_breaker_blocks(bars, obs, events)

        current_price = bars[-1].close
        self._poi_tracker.refresh_from_obs(obs, tf, current_price)
        self._poi_tracker.refresh_from_fvgs(fvgs, tf)
        self._poi_tracker.refresh_from_ifvgs(ifvgs, tf)
        self._poi_tracker.refresh_from_breakers(breakers, tf)

    def evaluate_all_taps(
        self, store: MultiTimeframeStore, current_price: float, now_utc: datetime
    ) -> list[Signal]:
        signals: list[Signal] = []
        if not self._is_warm(store):
            return signals

        self._update_caches(store)

        h4_bias = self._bias(store.get(Timeframe.H4), self._cfg.swing_detection.fractal_n_long)
        h1_bias = self._bias(store.get(Timeframe.H1), self._cfg.swing_detection.fractal_n_long)
        m15_bias = self._bias(store.get(Timeframe.M15), self._cfg.swing_detection.fractal_n_medium)

        tapped = self._poi_tracker.check_taps(current_price, now_utc)
        if not tapped:
            return signals

        candidates: list[TrackedPOI] = []
        for poi in tapped:
            allow_long = m15_bias == "bullish" or h4_bias == "bullish"
            allow_short = m15_bias == "bearish" or h4_bias == "bearish"
            if poi.direction == SignalDirection.LONG and allow_long:
                candidates.append(poi)
            elif poi.direction == SignalDirection.SHORT and allow_short:
                candidates.append(poi)
            else:
                self._bump_reject(
                    f"bias_skip_{poi.direction.value}(M15={m15_bias},H4={h4_bias})"
                )

        for poi in candidates:
            signal = self._evaluate_for_poi(
                store, poi, current_price, now_utc,
                h4_bias=h4_bias, h1_bias=h1_bias, m15_bias=m15_bias,
            )
            if signal is not None:
                signals.append(signal)
                self._poi_tracker.mark_fired(poi.poi_id, now_utc)
        return signals

    def _is_warm(self, store: MultiTimeframeStore) -> bool:
        return (
            len(store.get(Timeframe.M15)) >= 50
            and len(store.get(Timeframe.M5)) >= 50
            and len(store.get(Timeframe.M1)) >= 20
            and len(store.get(Timeframe.H1)) >= 20
            and len(store.get(Timeframe.H4)) >= 20
        )

    def _update_caches(self, store: MultiTimeframeStore) -> None:
        self._cached_m5 = store.get(Timeframe.M5)
        self._cached_m1 = store.get(Timeframe.M1)

    def _bias(self, bars: list[Bar], fractal_n: int) -> str | None:
        if len(bars) < fractal_n * 2 + 1:
            return None
        swings = find_swings(bars, n=fractal_n)
        events = detect_structure_events(bars, swings, displacement_threshold=0)
        return current_bias(events)

    def _evaluate_for_poi(
        self,
        store: MultiTimeframeStore,
        poi: TrackedPOI,
        current_price: float,
        now_utc: datetime,
        h4_bias: str | None = None,
        h1_bias: str | None = None,
        m15_bias: str | None = None,
    ) -> Signal | None:
        m15 = store.get(Timeframe.M15)
        d1 = store.get(Timeframe.D1)
        w1 = store.get(Timeframe.W1)
        direction_str = "long" if poi.direction == SignalDirection.LONG else "short"
        expected_bias = "bullish" if poi.direction == SignalDirection.LONG else "bearish"

        if h4_bias is None:
            h4_bias = self._bias(store.get(Timeframe.H4), self._cfg.swing_detection.fractal_n_long)
        if h1_bias is None:
            h1_bias = self._bias(store.get(Timeframe.H1), self._cfg.swing_detection.fractal_n_long)
        if m15_bias is None:
            m15_bias = self._bias(m15, self._cfg.swing_detection.fractal_n_medium)

        kz_status = evaluate_killzones(
            now_utc, self._clock, self._cfg.killzones, self._cfg.silver_bullet_windows
        )
        if not kz_status.in_any:
            self._bump_reject("no_killzone")
            return None

        m15_atr = atr_simple(m15, self._cfg.volatility.fallback_atr_period)
        swing_min = self._cfg.swing_detection.magnitude_atr_multiple * m15_atr
        m15_swings = find_swings(
            m15, n=self._cfg.swing_detection.fractal_n_medium, magnitude_filter=swing_min
        )

        if check_inducement(m15_swings, m15_atr).is_inducement:
            self._bump_reject("inducement")
            return None

        m15_liq = detect_liquidity_levels(
            m15_swings,
            equal_tolerance=self._cfg.liquidity.equal_high_tolerance_atr_multiple * m15_atr,
        )
        m15_sweeps = detect_sweeps(
            m15,
            m15_liq,
            wick_excess_min=self._cfg.liquidity.sweep_wick_atr_multiple * m15_atr,
            retracement_min=self._cfg.liquidity.sweep_retracement_pct,
        )
        sweep_reclaims = detect_sweep_reclaim(
            m15,
            m15_liq,
            sweep_wick_min=self._cfg.liquidity.sweep_wick_atr_multiple * m15_atr,
            reclaim_window_bars=5,
            atr=m15_atr,
            displacement_atr_multiple=1.0,
        )

        nested = self._check_nested_poi(
            direction=poi.direction,
            m15_poi_low=poi.zone_low,
            m15_poi_high=poi.zone_high,
            m5_bars=self._cached_m5,
            m1_bars=self._cached_m1,
        )
        refined_poi_low = nested["refined_low"] or poi.zone_low
        refined_poi_high = nested["refined_high"] or poi.zone_high
        refined_midpoint = (refined_poi_low + refined_poi_high) / 2.0
        nested_m5_refined = nested["m5_refined"]
        nested_m1_mss = nested["m1_mss"]

        htf_levels = collect_all_levels(d1, w1)
        m15_obs_full = find_order_blocks(
            m15, detect_structure_events(m15, m15_swings, displacement_threshold=0), 1.2, False
        )
        m15_fvgs_full = find_fvgs(m15, min_size=0.2 * m15_atr)
        stack = analyze_poi_stack(
            poi.direction, refined_poi_low, refined_poi_high,
            m15_obs_full, m15_fvgs_full, htf_levels,
        )

        if poi.origin_tf == Timeframe.M1 and stack.overlap_count < 2:
            self._bump_reject("m1_standalone")
            return None

        sweep_kind = (
            "sell_side_liquidity" if poi.direction == SignalDirection.LONG
            else "buy_side_liquidity"
        )
        recent_sweep_obj = recent_sweep(m15_sweeps, current_index=len(m15) - 1, lookback=10)
        with_sweep = (
            recent_sweep_obj is not None and recent_sweep_obj.kind.value == sweep_kind
        )
        sr = latest_sweep_reclaim(sweep_reclaims, current_index=len(m15) - 1, lookback=10)
        with_reclaim = sr is not None and sr.kind.value == sweep_kind

        pullback = check_first_pullback(direction=poi.direction, m1_bars=self._cached_m1)
        freshness = poi_freshness(poi, now_utc)
        flow = estimate_order_flow(self._cached_m5, lookback=15)

        judas_aligned = False
        if self._cached_m1 and now_utc.hour >= 6:
            asian = compute_asian_range(self._cached_m1, now_utc)
            if asian is not None:
                judas = detect_judas_swing(asian, self._cached_m1, london_open_hour_utc=7)
                if judas is not None and judas.direction == direction_str:
                    judas_aligned = True

        contributions: dict[str, int] = {}
        reasons: list[str] = []
        L = self._cfg.confluence.layers

        if h4_bias == expected_bias and m15_bias == expected_bias:
            contributions["htf_bias"] = L.get("htf_bias", 4)
            reasons.append(f"H4+M15 {expected_bias}")
        else:
            contributions["htf_bias"] = L.get("htf_bias", 4) // 2
            reasons.append(f"H4={h4_bias}/M15={m15_bias}")
        if h1_bias == expected_bias:
            reasons.append(f"H1 {h1_bias}")

        poi_quality_score = L.get("poi_quality", 4) // 2
        if nested_m5_refined:
            poi_quality_score += 1
        if freshness.bonus > 0:
            poi_quality_score += 1
        poi_quality_score = min(poi_quality_score, L.get("poi_quality", 4))
        contributions["poi_quality"] = poi_quality_score
        reasons.append(f"{poi.kind.value} tap [{freshness.label}]")
        if nested_m5_refined:
            reasons.append("M5 refined")

        if with_reclaim:
            contributions["liquidity"] = L.get("liquidity", 5)
            reasons.append(f"sweep+reclaim ({sr.reclaim_quality.value})")
        elif with_sweep:
            contributions["liquidity"] = L.get("liquidity", 5) - 2
            reasons.append(f"{sweep_kind} sweep")

        structure_score = 0
        if nested_m1_mss:
            structure_score += 2
            reasons.append("M1 MSS")
        if pullback.confirmed:
            structure_score += 2
            reasons.append("first pullback")
        contributions["structure"] = min(structure_score, L.get("structure", 3))

        if stack.stack_score > 0:
            contributions["stack"] = L.get("stack", 4) if stack.overlap_count >= 3 else 2
            reasons.extend(stack.notes)

        if kz_status.in_primary or kz_status.in_overlap_highest:
            kz_score = L.get("killzone", 2)
            if kz_status.in_silver_bullet:
                kz_score = min(kz_score + 1, L.get("killzone", 2) + 1)
                reasons.append("SilverBullet")
            contributions["killzone"] = kz_score
            reasons.append(f"KZ:{kz_status.active_zone_name}")

        if flow is not None and flow_aligned_with_direction(flow, direction_str, min_pressure=0.55):
            contributions["flow"] = L.get("flow", 2)
            reasons.append(f"flow {flow.direction}")

        if judas_aligned:
            contributions["judas"] = L.get("judas", 1)
            reasons.append("Judas aligned")

        result = self._scorer.score(contributions, reasons)
        if result.tier == SignalTier.BRONZE:
            self._bump_reject(f"bronze({result.score}/{result.max_score})")
            return None

        entry = current_price
        dynamic_tp = self._compute_dynamic_tp(
            direction=poi.direction,
            entry_price=entry,
            m15_swings=m15_swings,
            htf_levels=htf_levels,
        )
        sl_dist = self._sl_target
        if poi.direction == SignalDirection.LONG:
            sl_price = entry - sl_dist
            tp_prices = [dynamic_tp] if dynamic_tp is not None else [entry + t for t in self._tp_targets]
        else:
            sl_price = entry + sl_dist
            tp_prices = [dynamic_tp] if dynamic_tp is not None else [entry - t for t in self._tp_targets]

        poi_type_tag = "OB" if poi.kind == POIKind.OB else "FVG"
        return Signal(
            signal_id=Signal.make_id(),
            timestamp=now_utc,
            symbol=self._cfg.symbol,
            direction=poi.direction,
            entry_price=self._resolver.round_price("xauusd", entry),
            sl_price=self._resolver.round_price("xauusd", sl_price),
            tp_prices=[self._resolver.round_price("xauusd", t) for t in tp_prices],
            tier=result.tier,
            confluence_score=result.score,
            confluence_max=result.max_score,
            confluence_breakdown=result.breakdown,
            setup_type=self._classify_setup(
                poi.direction, poi_type_tag, kz_status, with_sweep, nested_m5_refined, poi.origin_tf
            ),
            reason=" | ".join(reasons),
            htf_bias=h4_bias,
            killzone=kz_status.active_zone_name,
            in_silver_bullet=kz_status.in_silver_bullet,
            poi_low=self._resolver.round_price("xauusd", refined_poi_low),
            poi_high=self._resolver.round_price("xauusd", refined_poi_high),
            poi_midpoint=self._resolver.round_price("xauusd", refined_midpoint),
            use_limit_entry=False,
            nested_m5_refined=nested_m5_refined,
            nested_m1_mss=nested_m1_mss,
        )

    @staticmethod
    def _classify_setup(
        direction: SignalDirection,
        poi_type: str,
        kz_status: KillzoneStatus,
        with_sweep: bool,
        m5_refined: bool,
        origin_tf: Timeframe = Timeframe.M15,
    ) -> str:
        dir_tag = "Bull" if direction == SignalDirection.LONG else "Bear"
        kz_tag = (kz_status.active_zone_name or "noKZ").replace(" ", "")
        sweep_tag = "Sweep" if with_sweep else "NoSweep"
        refined_tag = "Refined" if m5_refined else "Raw"
        return f"{origin_tf.value}_{poi_type}_{dir_tag}_{kz_tag}_{sweep_tag}_{refined_tag}"

    def _check_nested_poi(
        self,
        direction: SignalDirection,
        m15_poi_low: float,
        m15_poi_high: float,
        m5_bars: list[Bar],
        m1_bars: list[Bar],
    ) -> dict:
        result = {
            "m5_refined": False,
            "m1_mss": False,
            "refined_low": None,
            "refined_high": None,
        }
        if len(m5_bars) < 30 or len(m1_bars) < 20:
            return result

        m5_atr = atr_simple(m5_bars, period=14)
        m5_swings = find_swings(m5_bars, n=2, magnitude_filter=0.3 * m5_atr)
        m5_events = detect_structure_events(
            m5_bars, m5_swings, displacement_threshold=1.0 * m5_atr
        )
        m5_obs = find_order_blocks(
            m5_bars,
            m5_events,
            displacement_multiple=1.2,
            require_fvg=False,
        )
        m5_fvgs = find_fvgs(m5_bars, min_size=0.2 * m5_atr)

        target_kind = (
            "bullish_ob" if direction == SignalDirection.LONG else "bearish_ob"
        )
        target_fvg_kind = (
            "bullish_fvg" if direction == SignalDirection.LONG else "bearish_fvg"
        )

        for ob in reversed(m5_obs):
            if ob.kind.value != target_kind or ob.mitigated:
                continue
            if m15_poi_low <= ob.midpoint <= m15_poi_high:
                result["m5_refined"] = True
                result["refined_low"] = ob.zone_low
                result["refined_high"] = ob.zone_high
                break

        if not result["m5_refined"]:
            for fvg in reversed(m5_fvgs):
                if fvg.kind.value != target_fvg_kind or fvg.filled:
                    continue
                if m15_poi_low <= fvg.midpoint <= m15_poi_high:
                    result["m5_refined"] = True
                    result["refined_low"] = fvg.zone_low
                    result["refined_high"] = fvg.zone_high
                    break

        recent_m1 = m1_bars[-30:]
        m1_atr = atr_simple(recent_m1, period=14)
        m1_swings = find_swings(recent_m1, n=2, magnitude_filter=0.2 * m1_atr)
        m1_events = detect_structure_events(
            recent_m1, m1_swings, displacement_threshold=1.0 * m1_atr
        )
        target_events = (
            (StructureEventType.MSS_UP, StructureEventType.CHOCH_UP)
            if direction == SignalDirection.LONG
            else (StructureEventType.MSS_DOWN, StructureEventType.CHOCH_DOWN)
        )
        result["m1_mss"] = any(e.event_type in target_events for e in m1_events[-5:])
        return result


    def _compute_dynamic_tp(
        self,
        direction: SignalDirection,
        entry_price: float,
        m15_swings: list,
        htf_levels: list,
    ) -> float | None:
        tp_min = self._tp_targets[0] if self._tp_targets else 5.0
        tp_max = self._tp_targets[-1] if self._tp_targets else 25.0

        candidates: list[float] = []

        if direction == SignalDirection.LONG:
            for sw in m15_swings:
                if sw.kind == StructurePoint.SWING_HIGH and sw.price > entry_price:
                    candidates.append(sw.price)
            for lvl in htf_levels:
                if lvl.price > entry_price:
                    candidates.append(lvl.price)
        else:
            for sw in m15_swings:
                if sw.kind == StructurePoint.SWING_LOW and sw.price < entry_price:
                    candidates.append(sw.price)
            for lvl in htf_levels:
                if lvl.price < entry_price:
                    candidates.append(lvl.price)

        if not candidates:
            return None

        if direction == SignalDirection.LONG:
            valid = sorted(
                [c for c in candidates if (c - entry_price) >= tp_min]
            )
            if not valid:
                return entry_price + tp_min
            target = valid[0]
            if (target - entry_price) > tp_max:
                target = entry_price + tp_max
            return target - 0.10
        else:
            valid = sorted(
                [c for c in candidates if (entry_price - c) >= tp_min], reverse=True
            )
            if not valid:
                return entry_price - tp_min
            target = valid[0]
            if (entry_price - target) > tp_max:
                target = entry_price - tp_max
            return target + 0.10


def _m1_close(store: MultiTimeframeStore) -> float | None:
    last = store.last(Timeframe.M1)
    if last is None:
        return None
    return last.close
