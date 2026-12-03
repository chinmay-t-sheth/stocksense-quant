"""The wallet: cash, shares held, and the value of both.

It only does bookkeeping. It never decides anything and never fetches prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from backtest.models import ClosedTrade, Fill, Side


class InsufficientCash(Exception):
    """A buy costs more than the cash available."""


class InsufficientShares(Exception):
    """A sell asks for more shares than are held."""


@dataclass
class Position:
    quantity: int
    avg_cost: float   # per share, buy-side costs included
    opened_on: date   # date of the first buy of this holding


class Portfolio:
    def __init__(self, initial_cash: float) -> None:
        if initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.positions: dict[str, Position] = {}
        self.closed_trades: list[ClosedTrade] = []

    def quantity(self, symbol: str) -> int:
        position = self.positions.get(symbol)
        return position.quantity if position else 0

    def apply_fill(self, fill: Fill) -> ClosedTrade | None:
        """Update cash and holdings. Returns a ClosedTrade for a sell."""
        if fill.side is Side.BUY:
            self._apply_buy(fill)
            return None
        return self._apply_sell(fill)

    def _apply_buy(self, fill: Fill) -> None:
        outlay = fill.gross_value + fill.costs
        if outlay > self.cash:
            raise InsufficientCash(
                f"Need {outlay:.2f} to buy {fill.quantity} {fill.symbol}, "
                f"but cash is {self.cash:.2f}"
            )
        self.cash -= outlay

        position = self.positions.get(fill.symbol)
        if position is None:
            self.positions[fill.symbol] = Position(
                quantity=fill.quantity,
                avg_cost=outlay / fill.quantity,
                opened_on=fill.filled_on,
            )
        else:
            total_cost = position.avg_cost * position.quantity + outlay
            position.quantity += fill.quantity
            position.avg_cost = total_cost / position.quantity

    def _apply_sell(self, fill: Fill) -> ClosedTrade:
        position = self.positions.get(fill.symbol)
        held = position.quantity if position else 0
        if fill.quantity > held:
            raise InsufficientShares(
                f"Cannot sell {fill.quantity} {fill.symbol}; only {held} held"
            )

        proceeds = fill.gross_value - fill.costs
        cost_basis = fill.quantity * position.avg_cost
        self.cash += proceeds

        trade = ClosedTrade(
            symbol=fill.symbol,
            quantity=fill.quantity,
            entry_date=position.opened_on,
            exit_date=fill.filled_on,
            avg_cost=position.avg_cost,
            exit_price=fill.price,
            sell_costs=fill.costs,
            pnl=proceeds - cost_basis,
        )
        self.closed_trades.append(trade)

        position.quantity -= fill.quantity
        if position.quantity == 0:
            del self.positions[fill.symbol]
        return trade

    def market_value(self, prices: dict[str, float]) -> float:
        """Value of all held shares at the given prices."""
        total = 0.0
        for symbol, position in self.positions.items():
            if symbol not in prices:
                raise KeyError(f"No price supplied for held symbol {symbol}")
            total += position.quantity * prices[symbol]
        return total

    def equity(self, prices: dict[str, float]) -> float:
        """Cash plus the value of everything held."""
        return self.cash + self.market_value(prices)