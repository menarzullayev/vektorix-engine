"""Trade direction.

A single ``Side`` serves every BUY/SELL context — Signal direction, OrderRequest
side, and the side of a broker position/order/deal. Modelling it once avoids a
proliferation of parallel BUY/SELL enums that would have to be kept in sync.
"""

from __future__ import annotations

import enum


class Side(enum.Enum):
    """Direction of a signal, order, deal, or position."""

    BUY = "BUY"
    SELL = "SELL"

    @property
    def opposite(self) -> Side:
        """The exit/reversal direction (used by exit-order reversal guards, P7)."""
        return Side.SELL if self is Side.BUY else Side.BUY
