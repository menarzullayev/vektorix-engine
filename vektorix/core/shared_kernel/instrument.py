"""Instrument value object.

The tradable symbol a Signal / order / position / market-data quote references.
A symbol is canonical *within its Account's single provider* (I-015: no
cross-provider Account); the optional ``provider`` binds the symbol to that
provider's namespace (e.g. an Exness ``XAUUSDm`` vs an XM ``GOLD``).
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ContractError
from .identifiers import ProviderId


@dataclass(frozen=True, slots=True)
class Instrument:
    """A broker-namespace tradable symbol."""

    symbol: str
    provider: ProviderId | None = None

    def __post_init__(self) -> None:
        if not self.symbol or not self.symbol.strip():
            raise ContractError("Instrument.symbol must be a non-empty string")
        object.__setattr__(self, "symbol", self.symbol.strip())

    def __str__(self) -> str:
        return self.symbol if self.provider is None else f"{self.provider}:{self.symbol}"
