from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from scalp.brokers.base import AccountInfo, Broker
from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import RiskConfig
from scalp.core.clock import Clock
from scalp.monitoring.logger import get_logger
from scalp.risk.adaptive_risk import AdaptiveRisk
from scalp.risk.filters.margin import check_margin
from scalp.risk.filters.news import NewsCalendar
from scalp.risk.filters.session import check_session
from scalp.risk.sizer import PositionSizer, SizingResult
from scalp.state.repository import Repository
from scalp.strategy.signal import Signal, SignalTier


_TIER_SIZE_SCALE: dict[SignalTier, float] = {
    SignalTier.DIAMOND: 1.00,
    SignalTier.GOLD: 0.70,
    SignalTier.SILVER: 0.40,
    SignalTier.BRONZE: 0.0,
}

SETUP_WR_MIN_SAMPLES = 30
SETUP_WR_MIN_THRESHOLD = 0.60

_log = get_logger("risk")


@dataclass(slots=True)
class RiskDecision:
    approved: bool
    signal: Signal | None
    sizing: SizingResult | None
    rejected_reason: str = ""
    risk_pct: float = 0.0
    tier: SignalTier | None = None


class RiskPolicy:
    def __init__(
        self,
        cfg: RiskConfig,
        broker: Broker,
        resolver: SymbolResolver,
        clock: Clock,
        adaptive: AdaptiveRisk,
        news: NewsCalendar,
        kill_switch_path: Path,
        symbol: str,
        repository: Repository | None = None,
    ) -> None:
        self._cfg = cfg
        self._broker = broker
        self._resolver = resolver
        self._clock = clock
        self._adaptive = adaptive
        self._news = news
        self._kill_switch = kill_switch_path
        self._symbol = symbol
        self._repo = repository
        self._sizer = PositionSizer(resolver)

    def evaluate(
        self,
        signal: Signal,
        now_utc: datetime,
        in_killzone: bool,
        existing_positions: int,
        current_exposure_pct: float = 0.0,
    ) -> RiskDecision:
        if self._kill_switch.exists():
            return self._reject(signal, "Kill switch active")

        if existing_positions >= self._cfg.position.max_concurrent:
            return self._reject(
                signal,
                f"Position limit reached ({existing_positions}/{self._cfg.position.max_concurrent})",
            )

        if current_exposure_pct >= self._cfg.position.total_exposure_cap_pct:
            return self._reject(
                signal,
                f"Total exposure cap reached ({current_exposure_pct:.0%} >= {self._cfg.position.total_exposure_cap_pct:.0%})",
            )

        ok, reason = check_session(
            now_utc,
            self._cfg.filters.session,
            self._clock,
            in_killzone,
            time_exit_cfg=self._cfg.time_exit,
        )
        if not ok:
            return self._reject(signal, reason)

        ok, reason = self._news.check(
            now_utc,
            self._cfg.filters.news,
            self._cfg.filters.news.impact_levels_blocked,
        )
        if not ok:
            return self._reject(signal, reason)

        try:
            account: AccountInfo = self._broker.account_info()
        except Exception as exc:
            return self._reject(signal, f"Account info unavailable: {exc}")

        ok, reason = check_margin(account.margin_level, self._cfg.filters.margin)
        if not ok:
            return self._reject(signal, reason)

        sl_distance_usd = abs(signal.entry_price - signal.sl_price)
        if sl_distance_usd < self._cfg.stop_loss.floor_price_move_usd:
            return self._reject(
                signal,
                f"SL too tight (${sl_distance_usd:.2f} < ${self._cfg.stop_loss.floor_price_move_usd:.2f})",
            )
        if sl_distance_usd > self._cfg.stop_loss.ceiling_price_move_usd:
            return self._reject(
                signal,
                f"SL too wide (${sl_distance_usd:.2f} > ${self._cfg.stop_loss.ceiling_price_move_usd:.2f})",
            )

        if self._repo is not None and signal.setup_type:
            samples, smoothed_wr = self._repo.setup_type_smoothed_wr(
                signal.setup_type, lookback=SETUP_WR_MIN_SAMPLES
            )
            if samples >= SETUP_WR_MIN_SAMPLES and smoothed_wr < SETUP_WR_MIN_THRESHOLD:
                return self._reject(
                    signal,
                    f"Setup '{signal.setup_type}' WR {smoothed_wr:.0%} < {SETUP_WR_MIN_THRESHOLD:.0%} (n={samples})",
                )

        tier_scale = _TIER_SIZE_SCALE.get(signal.tier, 0.0)
        if tier_scale <= 0:
            return self._reject(signal, f"Tier {signal.tier.value} not tradable")
        base_risk = self._adaptive.current_risk_pct()
        risk_pct = base_risk * tier_scale

        remaining_exposure = max(
            0.0,
            self._cfg.position.total_exposure_cap_pct - current_exposure_pct,
        )
        if risk_pct > remaining_exposure:
            risk_pct = remaining_exposure
        if risk_pct <= 0:
            return self._reject(signal, "No exposure budget remaining")

        sizing = self._sizer.size(
            equity_usd=account.equity,
            risk_pct=risk_pct,
            entry_price=signal.entry_price,
            sl_price=signal.sl_price,
            logical_symbol="xauusd",
        )

        if sizing.lot_size <= 0:
            return self._reject(signal, "Computed lot size <= 0")

        return RiskDecision(
            approved=True,
            signal=signal,
            sizing=sizing,
            risk_pct=risk_pct,
            tier=signal.tier,
        )

    @staticmethod
    def _reject(signal: Signal, reason: str) -> RiskDecision:
        _log.info("Risk rejected | signal={} | reason={}", signal.signal_id, reason)
        return RiskDecision(approved=False, signal=signal, sizing=None, rejected_reason=reason)
