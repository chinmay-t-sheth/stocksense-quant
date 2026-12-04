"""Turns an Order into a Fill, or a Rejection.

The broker sees only the bar the order would execute on. It never decides
what to trade; it only decides whether and at what price it happens.
"""
from __future__ import annotations

from dataclasses import dataclass

from backtest.costs import CostModel
from backtest.models import Bar, Fill, Order, Rejection, Side


@dataclass(frozen=True)
class Quote:
    """What an order would cost if it ran now: after the volume cap and
    slippage, before the cash check."""
    order: Order
    bar: Bar
    quantity: int
    price: float
    costs: float

    @property
    def value(self) -> float:
        return self.quantity * self.price

    @property
    def cash_needed(self) -> float:
        return self.value + self.costs


class Broker:
    def __init__(
        self,
        cost_model: CostModel | None = None,
        slippage_bps: float = 5.0,       # assumption: 5 bps = 0.05%
        max_volume_pct: float = 0.10,    # assumption: at most 10% of day volume
    ) -> None:
        if not 0 <= slippage_bps < 10_000:
            raise ValueError("slippage_bps must be between 0 and 10,000")
        if not 0 < max_volume_pct <= 1:
            raise ValueError("max_volume_pct must be above 0 and at most 1")
        self.cost_model = cost_model if cost_model is not None else CostModel()
        self.slippage_bps = slippage_bps
        self.max_volume_pct = max_volume_pct

    def plan(
        self, order: Order, bar: Bar, held_quantity: int = 0
    ) -> Quote | Rejection:
        """Everything that decides price and size, except available cash."""
        if order.symbol != bar.symbol:
            raise ValueError(f"Order for {order.symbol} given a {bar.symbol} bar")
        if bar.date <= order.placed_on:
            raise ValueError(
                "An order cannot fill on the day it was placed or earlier; "
                "it fills on a later bar (no look-ahead)"
            )

        if bar.volume <= 0:
            return self._reject(order, bar, "no trading volume that day")

        if order.side is Side.SELL and order.quantity > held_quantity:
            return self._reject(
                order, bar,
                f"cannot sell {order.quantity}; only {held_quantity} held",
            )

        cap = int(bar.volume * self.max_volume_pct)
        quantity = min(order.quantity, cap)
        if quantity <= 0:
            return self._reject(order, bar, "volume cap leaves no tradable shares")

        slip = self.slippage_bps / 10_000
        price = bar.open * (1 + slip) if order.side is Side.BUY else bar.open * (1 - slip)
        costs = self.cost_model.total(order.side, quantity * price)
        return Quote(order=order, bar=bar, quantity=quantity, price=price, costs=costs)

    def execute(
        self, order: Order, bar: Bar, cash: float, held_quantity: int
    ) -> Fill | Rejection:
        quote = self.plan(order, bar, held_quantity)
        if isinstance(quote, Rejection):
            return quote

        if order.side is Side.BUY and quote.cash_needed > cash:
            return self._reject(
                order, bar,
                f"insufficient cash: need {quote.cash_needed:.2f}, have {cash:.2f}",
            )

        return Fill(
            symbol=order.symbol,
            side=order.side,
            quantity=quote.quantity,
            price=quote.price,
            costs=quote.costs,
            filled_on=bar.date,
        )

    @staticmethod
    def _reject(order: Order, bar: Bar, reason: str) -> Rejection:
        return Rejection(order=order, reason=reason, on=bar.date)