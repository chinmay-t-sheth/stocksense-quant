"""The contract every strategy follows."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from backtest.data import PriceHistory
from backtest.models import Order


@dataclass(frozen=True)
class PortfolioSnapshot:
    """A read-only picture of the wallet, handed to the strategy each day."""

    cash: float
    holdings: dict[str, int]  # symbol -> shares held
    equity: float             # cash + value of holdings at today's close


class Strategy(ABC):
    name: str = "unnamed"

    @abstractmethod
    def on_close(
        self, day: date, history: PriceHistory, portfolio: PortfolioSnapshot
    ) -> list[Order]:
        """Called after each day's close. Return orders for the next day.

        `history` ends at `day`; the future is not reachable from it.
        Orders must have placed_on == day.
        """