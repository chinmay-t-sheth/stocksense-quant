"""Plain data objects shared by the whole backtest package.

No logic, no network, no database. Just the nouns.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True)
class Order:
    """A wish: 'buy 10 shares of TCS'. Not yet executed."""

    symbol: str
    side: Side
    quantity: int
    placed_on: date

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("Order quantity must be a positive whole number")


@dataclass(frozen=True)
class Fill:
    """What really happened: shares changed hands at a price, with costs."""

    symbol: str
    side: Side
    quantity: int
    price: float   # per share, after slippage
    costs: float   # total brokerage, taxes and charges for this fill
    filled_on: date

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("Fill quantity must be a positive whole number")
        if self.price <= 0:
            raise ValueError("Fill price must be positive")
        if self.costs < 0:
            raise ValueError("Fill costs cannot be negative")

    @property
    def gross_value(self) -> float:
        return self.quantity * self.price


@dataclass(frozen=True)
class ClosedTrade:
    """The result of a sale: how much was made or lost, after all costs."""

    symbol: str
    quantity: int
    entry_date: date
    exit_date: date
    avg_cost: float     # per share, includes buy-side costs
    exit_price: float   # per share
    sell_costs: float
    pnl: float          # profit (+) or loss (-), net of all costs

    @property
    def holding_days(self) -> int:
        return (self.exit_date - self.entry_date).days

@dataclass(frozen=True)
class Bar:
    """One trading day of prices for one stock."""

    symbol: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: float

    def __post_init__(self) -> None:
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError(f"{self.symbol} {self.date}: prices must be positive")
        if self.high < self.low:
            raise ValueError(f"{self.symbol} {self.date}: high is below low")
        if self.volume < 0:
            raise ValueError(f"{self.symbol} {self.date}: volume cannot be negative")


@dataclass(frozen=True)
class Rejection:
    """An order the broker refused, with the reason. Always recorded."""

    order: Order
    reason: str
    on: date