from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TimeframesConfig(BaseModel):
    macro_bias: Literal["W1"] = "W1"
    daily_bias: Literal["D1"] = "D1"
    htf_bias: Literal["H4"] = "H4"
    intermediate: Literal["H1"] = "H1"
    poi: Literal["M15"] = "M15"
    confirmation: Literal["M5"] = "M5"
    entry: Literal["M1"] = "M1"


class StoreCapacityConfig(BaseModel):
    W1: int = 200
    D1: int = 500
    H4: int = 1000
    H1: int = 2000
    M15: int = 3000
    M5: int = 3000
    M1: int = 5000


class SwingDetectionConfig(BaseModel):
    fractal_n_short: int = 2
    fractal_n_medium: int = 3
    fractal_n_long: int = 5
    magnitude_atr_multiple: float = 0.3


class MarketStructureConfig(BaseModel):
    bos_confirmation: Literal["close", "wick"] = "close"
    mss_displacement_atr_multiple: float = 1.5


class OrderBlocksConfig(BaseModel):
    displacement_body_multiple: float = 1.5
    require_fvg_attached: bool = True
    require_volume_spike: bool = True
    volume_spike_multiple: float = 1.5


class FvgConfig(BaseModel):
    min_size_atr_multiple: float = 0.3
    ifvg_enabled: bool = True


class LiquidityConfig(BaseModel):
    equal_high_tolerance_atr_multiple: float = 0.1
    sweep_wick_atr_multiple: float = 0.15
    sweep_retracement_pct: float = 0.6
    trendline_min_points: int = 3
    trendline_r_squared_min: float = 0.95
    round_number_levels: list[float] = Field(default_factory=list)


class PremiumDiscountConfig(BaseModel):
    ote_low: float = 0.62
    ote_high: float = 0.79
    equilibrium: float = 0.50


class KillzoneWindow(BaseModel):
    start: str
    end: str
    tz: str = "UTC"
    tradable: bool = True
    priority: Literal["primary", "secondary", "highest"] | None = None


class SilverBulletWindow(BaseModel):
    start: str
    end: str
    tz: str


class PowerOfThreeConfig(BaseModel):
    enabled: bool = True
    asian_range_close_time: str = "06:00"
    asian_range_tz: str = "UTC"


class AdrConfig(BaseModel):
    short_lookback: int = 5
    long_lookback: int = 20
    max_consumed_for_entry: float = 0.80


class RegimeConfig(BaseModel):
    hmm_states: int = 4
    hmm_retrain_schedule: Literal["daily", "weekly"] = "weekly"
    tradable_states: list[str] = Field(default_factory=list)
    non_tradable_states: list[str] = Field(default_factory=list)


class VolatilityConfig(BaseModel):
    use_garch: bool = True
    garch_p: int = 1
    garch_q: int = 1
    fallback_atr_period: int = 14


class ConfluenceConfig(BaseModel):
    diamond_threshold: int = 25
    gold_threshold: int = 22
    silver_threshold: int = 19
    layers: dict[str, int] = Field(default_factory=dict)


class StrategyConfig(BaseModel):
    symbol: str = "XAUUSD"
    timeframes: TimeframesConfig = Field(default_factory=TimeframesConfig)
    store_capacity: StoreCapacityConfig = Field(default_factory=StoreCapacityConfig)
    swing_detection: SwingDetectionConfig = Field(default_factory=SwingDetectionConfig)
    market_structure: MarketStructureConfig = Field(default_factory=MarketStructureConfig)
    order_blocks: OrderBlocksConfig = Field(default_factory=OrderBlocksConfig)
    fvg: FvgConfig = Field(default_factory=FvgConfig)
    liquidity: LiquidityConfig = Field(default_factory=LiquidityConfig)
    premium_discount: PremiumDiscountConfig = Field(default_factory=PremiumDiscountConfig)
    killzones: dict[str, KillzoneWindow] = Field(default_factory=dict)
    silver_bullet_windows: list[SilverBulletWindow] = Field(default_factory=list)
    power_of_three: PowerOfThreeConfig = Field(default_factory=PowerOfThreeConfig)
    adr: AdrConfig = Field(default_factory=AdrConfig)
    regime: RegimeConfig = Field(default_factory=RegimeConfig)
    volatility: VolatilityConfig = Field(default_factory=VolatilityConfig)
    confluence: ConfluenceConfig = Field(default_factory=ConfluenceConfig)


class AdaptiveRiskTier(BaseModel):
    wr_min: float
    wr_max: float
    risk_pct: float


class MlConfidenceScalingConfig(BaseModel):
    enabled: bool = True
    formula: str = "base_risk * max(0.1, (p_win - 0.5) * 2.0)"


class ColdStartConfig(BaseModel):
    demo_min_trades: int = 100
    demo_min_wr: float = 0.60


class AdaptiveRiskConfig(BaseModel):
    rolling_window_trades: int = 20
    bayesian_smoothing_prior_alpha: float = 4.0
    bayesian_smoothing_prior_beta: float = 4.0
    tiers: list[AdaptiveRiskTier] = Field(default_factory=list)
    ml_confidence_scaling: MlConfidenceScalingConfig = Field(
        default_factory=MlConfidenceScalingConfig
    )
    max_risk_cap: float = 0.20
    cold_start: ColdStartConfig = Field(default_factory=ColdStartConfig)


class StopLossConfig(BaseModel):
    target_price_move_usd: float = 3.5
    floor_price_move_usd: float = 2.0
    ceiling_price_move_usd: float = 5.0
    buffer_quantile: float = 0.95
    buffer_min_points: int = 50


class TakeProfitConfig(BaseModel):
    tier_targets_usd: list[float] = Field(default_factory=lambda: [5.0, 10.0, 15.0, 20.0, 25.0])
    tier_close_pcts: list[float] = Field(default_factory=lambda: [0.2, 0.2, 0.2, 0.2, 0.2])
    breakeven_offset_points: int = 1
    sl_ladder_after_tier_hit: bool = True

    @field_validator("tier_close_pcts")
    @classmethod
    def _close_pcts_sum_to_one(cls, v: list[float]) -> list[float]:
        if abs(sum(v) - 1.0) > 1e-6:
            raise ValueError(f"tier_close_pcts must sum to 1.0, got {sum(v)}")
        return v


class TimeExitConfig(BaseModel):
    max_hold_minutes: int = 30
    abandon_if_no_progress_minutes: int = 5
    abandon_progress_threshold_r: float = 0.3
    enforce_friday_cutoff: bool = False
    friday_flatten_utc: str = "20:30"
    friday_no_new_after_utc: str = "19:00"
    weekend_gap_protection: bool = True
    weekend_flatten_utc: str = "21:00"


class ProfitLockLevel(BaseModel):
    mfe_r: float
    lock_r: float


class AdaptiveExitConfig(BaseModel):
    enabled: bool = True
    hold_minutes_by_tf: dict[str, int] = Field(
        default_factory=lambda: {"M1": 15, "M5": 45, "M15": 120}
    )
    be_move_at_r_multiple: float = 0.5
    profit_lock_ladder: list[ProfitLockLevel] = Field(
        default_factory=lambda: [
            ProfitLockLevel(mfe_r=0.5, lock_r=0.0),
            ProfitLockLevel(mfe_r=1.0, lock_r=0.3),
            ProfitLockLevel(mfe_r=1.5, lock_r=0.7),
            ProfitLockLevel(mfe_r=2.0, lock_r=1.2),
            ProfitLockLevel(mfe_r=2.5, lock_r=1.7),
        ]
    )
    trail_after_mfe_r: float = 2.5
    trail_distance_atr_multiple: float = 1.5


class SpreadFilterConfig(BaseModel):
    typical_max_points: int = 30
    hard_cap_points: int = 50


class NewsFilterTimingConfig(BaseModel):
    pre_event_minutes: int = 30
    post_event_minutes: int = 30
    impact_levels_blocked: list[str] = Field(default_factory=lambda: ["high"])


class SessionFilterConfig(BaseModel):
    require_killzone: bool = True
    rollover_skip_start_utc: str = "22:00"
    rollover_skip_end_utc: str = "23:00"


class MarginFilterConfig(BaseModel):
    min_level_pct: float = 500.0


class MlGatesConfig(BaseModel):
    setup_classifier_p_win_min: float = 0.65
    conformal_lower_ci_min: float = 0.60
    ensemble_disagreement_max: float = 0.15


class RiskFiltersConfig(BaseModel):
    spread: SpreadFilterConfig = Field(default_factory=SpreadFilterConfig)
    news: NewsFilterTimingConfig = Field(default_factory=NewsFilterTimingConfig)
    session: SessionFilterConfig = Field(default_factory=SessionFilterConfig)
    margin: MarginFilterConfig = Field(default_factory=MarginFilterConfig)
    ml_gates: MlGatesConfig = Field(default_factory=MlGatesConfig)


class SafetyConfig(BaseModel):
    kill_switch_file: str = "data/kill_switch.flag"


class AntiLossConfig(BaseModel):
    adversarial_stress_test_enabled: bool = True
    stress_test_regimes: list[str] = Field(default_factory=list)
    stress_test_min_pass: int = 2
    black_swan_sigma_threshold: float = 3.0
    black_swan_halt_minutes: int = 60
    pattern_saturation_lookback: int = 5
    pattern_saturation_pause_hours: int = 24
    drawdown_circuit_threshold_pct: float = 0.05
    drawdown_circuit_risk_override_pct: float = 0.005


class PositionConfig(BaseModel):
    max_concurrent: int = 3
    total_exposure_cap_pct: float = 0.45
    per_poi_cooldown_minutes: int = 30


class RiskConfig(BaseModel):
    position: PositionConfig = Field(default_factory=PositionConfig)
    adaptive_risk_table: AdaptiveRiskConfig = Field(default_factory=AdaptiveRiskConfig)
    stop_loss: StopLossConfig = Field(default_factory=StopLossConfig)
    take_profit: TakeProfitConfig = Field(default_factory=TakeProfitConfig)
    time_exit: TimeExitConfig = Field(default_factory=TimeExitConfig)
    adaptive_exit: AdaptiveExitConfig = Field(default_factory=AdaptiveExitConfig)
    filters: RiskFiltersConfig = Field(default_factory=RiskFiltersConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    anti_loss: AntiLossConfig = Field(default_factory=AntiLossConfig)


class SymbolSpec(BaseModel):
    broker_symbol: str
    digits: int = 2
    point: float = 0.01
    contract_size: float = 100.0
    min_lot: float = 0.01
    max_lot: float = 100.0
    lot_step: float = 0.01
    tick_value_usd: float = 1.0
    typical_spread_points: int = 25
    commission_per_lot_rt_usd: float = 0.0
    available: bool = True


class BrokerSymbolMap(BaseModel):
    xauusd: SymbolSpec
    dxy: SymbolSpec | None = None
    us10y: SymbolSpec | None = None


class SymbolsConfig(BaseModel):
    brokers: dict[str, BrokerSymbolMap] = Field(default_factory=dict)


class BrokerConnectionConfig(BaseModel):
    timeout_ms: int = 20000
    terminal_path_env: str = "MT5_PATH"
    login_env: str = "MT5_LOGIN"
    password_env: str = "MT5_PASSWORD"
    server_env: str = "MT5_SERVER"


class BrokerOrderConfig(BaseModel):
    filling_mode: Literal["IOC", "FOK", "RETURN"] = "IOC"
    deviation_points: int = 20
    magic_strategy_id: int = 1
    comment_prefix: str = "scalp-v1"


class BrokerReconnectConfig(BaseModel):
    initial_delay_seconds: float = 1.0
    max_delay_seconds: float = 60.0
    backoff_multiplier: float = 2.0
    max_attempts: int = -1


class BrokerHeartbeatConfig(BaseModel):
    interval_seconds: float = 5.0
    max_tick_age_seconds: float = 30.0


class SessionDayConfig(BaseModel):
    open: str | None = None
    close: str | None = None


class BrokerConfig(BaseModel):
    name: str
    display_name: str = ""
    connection: BrokerConnectionConfig = Field(default_factory=BrokerConnectionConfig)
    server_timezone: str = "EET"
    server_dst_aware: bool = True
    order: BrokerOrderConfig = Field(default_factory=BrokerOrderConfig)
    reconnect: BrokerReconnectConfig = Field(default_factory=BrokerReconnectConfig)
    heartbeat: BrokerHeartbeatConfig = Field(default_factory=BrokerHeartbeatConfig)
    session_hours_utc: dict[str, SessionDayConfig] = Field(default_factory=dict)


class TelegramThrottleConfig(BaseModel):
    max_messages_per_second: int = 1
    low_priority_batch_seconds: int = 60


class TelegramCommandsConfig(BaseModel):
    enabled: list[str] = Field(default_factory=list)
    admin_only: list[str] = Field(default_factory=list)
    default_last_n: int = 10
    default_stats_period: Literal["all", "week", "month"] = "month"


class TelegramChannelAlertsConfig(BaseModel):
    order_opened: bool = True
    order_partial_close: bool = True
    order_full_close: bool = True
    order_error: bool = True
    daily_summary: bool = True
    daily_summary_utc: str = "21:00"
    kill_switch_toggle: bool = True
    drift_detected: bool = True
    consecutive_loss_alert: bool = True
    consecutive_loss_threshold: int = 3


class TelegramHeartbeatConfig(BaseModel):
    send_hourly_to_chat: bool = True
    send_hourly_to_channel: bool = False


class TelegramConfig(BaseModel):
    enabled: bool = True
    bot_token_env: str = "TELEGRAM_BOT_TOKEN"
    channel_id_env: str = "TELEGRAM_CHANNEL_ID"
    allowed_chat_ids_env: str = "TELEGRAM_ALLOWED_CHAT_IDS"
    throttle: TelegramThrottleConfig = Field(default_factory=TelegramThrottleConfig)
    commands: TelegramCommandsConfig = Field(default_factory=TelegramCommandsConfig)
    channel_alerts: TelegramChannelAlertsConfig = Field(
        default_factory=TelegramChannelAlertsConfig
    )
    heartbeat: TelegramHeartbeatConfig = Field(default_factory=TelegramHeartbeatConfig)


class LoggingSinkConfig(BaseModel):
    path: str
    level: str = "INFO"
    rotation: str = "50 MB"
    retention: str = "30 days"
    compression: str | None = None
    format: str | None = None
    serialize: bool = False
    backtrace: bool = False
    diagnose: bool = False
    filter: str | None = None


class LoggingConsoleConfig(BaseModel):
    enabled: bool = True
    level: str = "INFO"
    colorize: bool = True
    format: str = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>"
    )


class LoggingConfig(BaseModel):
    level: str = "INFO"
    console: LoggingConsoleConfig = Field(default_factory=LoggingConsoleConfig)
    sinks: dict[str, LoggingSinkConfig] = Field(default_factory=dict)


class MlModelConfig(BaseModel):
    enabled: bool = True
    type: str = ""
    base_models: list[str] = Field(default_factory=list)
    meta_learner: str = ""
    retrain_schedule: str = "weekly"
    retrain_min_samples: int = 50
    p_win_threshold: float = 0.65
    diamond_threshold: float = 0.85
    gold_threshold: float = 0.70
    silver_threshold: float = 0.65
    horizon_hours: int = 4
    require_alignment_with_signal: bool = True
    targets_usd: list[float] = Field(default_factory=list)
    horizons_minutes: list[int] = Field(default_factory=list)
    abandon_threshold: float = 0.3
    n_states: int = 4
    methods: list[str] = Field(default_factory=list)
    contamination: float = 0.05
    retrain_schedule_hours: int = 4


class ConformalConfig(BaseModel):
    enabled: bool = True
    method: str = "split_conformal"
    alpha: float = 0.10
    recalibration_schedule: str = "weekly"


class DriftDetectionConfig(BaseModel):
    enabled: bool = True
    feature_drift_test: str = "ks"
    feature_drift_p_threshold: float = 0.01
    prediction_drift_pct_threshold: float = 0.05
    realized_vs_predicted_wr_max_delta: float = 0.05
    check_every_n_trades: int = 20


class OllamaUseCasesConfig(BaseModel):
    news_sentiment: bool = True
    fomc_parsing: bool = True
    market_context: bool = True
    trade_post_mortem: bool = False


class OllamaConfig(BaseModel):
    enabled: bool = True
    host_env: str = "OLLAMA_HOST"
    model_env: str = "OLLAMA_MODEL"
    timeout_seconds: int = 30
    cache_size: int = 200
    fallback_on_error: Literal["skip", "fail"] = "skip"
    use_cases: OllamaUseCasesConfig = Field(default_factory=OllamaUseCasesConfig)


class EnsembleDisagreementConfig(BaseModel):
    std_max: float = 0.15


class AdversarialStressTestConfig(BaseModel):
    enabled: bool = True
    regimes: list[str] = Field(default_factory=list)
    min_pass: int = 2


class MlConfig(BaseModel):
    enabled: bool = True
    model_dir: str = "data/models"
    registry_file: str = "data/models/registry.json"
    models: dict[str, MlModelConfig] = Field(default_factory=dict)
    conformal: ConformalConfig = Field(default_factory=ConformalConfig)
    drift_detection: DriftDetectionConfig = Field(default_factory=DriftDetectionConfig)
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)
    ensemble_disagreement: EnsembleDisagreementConfig = Field(
        default_factory=EnsembleDisagreementConfig
    )
    adversarial_stress_test: AdversarialStressTestConfig = Field(
        default_factory=AdversarialStressTestConfig
    )


class NewsSourceConfig(BaseModel):
    enabled: bool = True
    url: str = ""
    refresh_minutes: int = 30


class NewsLlmSentimentConfig(BaseModel):
    enabled: bool = True
    use_ollama: bool = True
    inject_into_confluence: bool = True
    confluence_layer_points: int = 2


class NewsFilterConfig(BaseModel):
    enabled: bool = True
    sources: dict[str, NewsSourceConfig] = Field(default_factory=dict)
    blocked_currencies: list[str] = Field(default_factory=lambda: ["USD"])
    blocked_impact_levels: list[str] = Field(default_factory=lambda: ["high"])
    gold_specific_events: list[str] = Field(default_factory=list)
    pause_minutes_before: int = 30
    pause_minutes_after: int = 30
    cpi_nfp_full_session_skip: bool = True
    llm_sentiment: NewsLlmSentimentConfig = Field(default_factory=NewsLlmSentimentConfig)


class InterMarketAssetConfig(BaseModel):
    source: Literal["yfinance", "fred", "mt5", "computed"] = "yfinance"
    yahoo_symbol: str = ""
    fred_series_id: str = ""
    fallback_mt5_symbol_resolver_key: str = ""
    fallback_yahoo_symbol: str = ""
    refresh_minutes: int = 60
    timeframes: list[str] = Field(default_factory=list)
    confluence_weight: int = 1
    numerator_symbol: str = ""
    denominator_symbol: str = ""
    extreme_high_percentile: float = 0.90
    extreme_low_percentile: float = 0.10


class CotReportConfig(BaseModel):
    enabled: bool = False
    url: str = ""
    refresh_schedule: str = "weekly_friday"


class InterMarketConfig(BaseModel):
    enabled: bool = True
    dxy: InterMarketAssetConfig | None = None
    us10y: InterMarketAssetConfig | None = None
    gold_silver_ratio: InterMarketAssetConfig | None = None
    cot_report: CotReportConfig = Field(default_factory=CotReportConfig)


class AppConfig(BaseModel):
    strategy: StrategyConfig
    risk: RiskConfig
    symbols: SymbolsConfig
    broker: BrokerConfig
    telegram: TelegramConfig
    logging: LoggingConfig
    ml: MlConfig
    news_filter: NewsFilterConfig
    inter_market: InterMarketConfig

    model_config = {"frozen": False, "extra": "forbid"}
