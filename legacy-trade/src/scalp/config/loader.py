from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from scalp.config.models import (
    AppConfig,
    BrokerConfig,
    InterMarketConfig,
    LoggingConfig,
    MlConfig,
    NewsFilterConfig,
    RiskConfig,
    StrategyConfig,
    SymbolsConfig,
    TelegramConfig,
)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Config root must be a mapping in {path}, got {type(data).__name__}")
    return data


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _config_dir() -> Path:
    return _project_root() / "config"


def load_strategy(path: Path | None = None) -> StrategyConfig:
    path = path or _config_dir() / "strategy.yaml"
    return StrategyConfig.model_validate(_read_yaml(path))


def load_risk(path: Path | None = None) -> RiskConfig:
    path = path or _config_dir() / "risk.yaml"
    return RiskConfig.model_validate(_read_yaml(path))


def load_symbols(path: Path | None = None) -> SymbolsConfig:
    path = path or _config_dir() / "symbols.yaml"
    return SymbolsConfig.model_validate(_read_yaml(path))


def load_broker(broker_name: str, path: Path | None = None) -> BrokerConfig:
    path = path or _config_dir() / "brokers" / f"{broker_name}.yaml"
    return BrokerConfig.model_validate(_read_yaml(path))


def load_telegram(path: Path | None = None) -> TelegramConfig:
    path = path or _config_dir() / "telegram.yaml"
    return TelegramConfig.model_validate(_read_yaml(path))


def load_logging(path: Path | None = None) -> LoggingConfig:
    path = path or _config_dir() / "logging.yaml"
    return LoggingConfig.model_validate(_read_yaml(path))


def load_ml(path: Path | None = None) -> MlConfig:
    path = path or _config_dir() / "ml.yaml"
    return MlConfig.model_validate(_read_yaml(path))


def load_news_filter(path: Path | None = None) -> NewsFilterConfig:
    path = path or _config_dir() / "news_filter.yaml"
    return NewsFilterConfig.model_validate(_read_yaml(path))


def load_inter_market(path: Path | None = None) -> InterMarketConfig:
    path = path or _config_dir() / "inter_market.yaml"
    return InterMarketConfig.model_validate(_read_yaml(path))


def load_app_config(broker_name: str = "exness_demo") -> AppConfig:
    return AppConfig(
        strategy=load_strategy(),
        risk=load_risk(),
        symbols=load_symbols(),
        broker=load_broker(broker_name),
        telegram=load_telegram(),
        logging=load_logging(),
        ml=load_ml(),
        news_filter=load_news_filter(),
        inter_market=load_inter_market(),
    )
