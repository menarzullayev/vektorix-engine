from __future__ import annotations


class ScalpError(Exception):
    pass


class ConfigError(ScalpError):
    pass


class BrokerError(ScalpError):
    pass


class ConnectionError(BrokerError):
    pass


class OrderError(BrokerError):
    pass


class SymbolNotFoundError(BrokerError):
    pass


class DataError(ScalpError):
    pass


class DataGapError(DataError):
    pass


class StrategyError(ScalpError):
    pass


class RiskRejectError(ScalpError):
    def __init__(self, reason: str, signal_id: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.signal_id = signal_id


class MlError(ScalpError):
    pass


class ModelNotLoadedError(MlError):
    pass


class TelegramError(ScalpError):
    pass


class KillSwitchActiveError(ScalpError):
    pass
