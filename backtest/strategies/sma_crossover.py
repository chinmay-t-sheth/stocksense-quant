"""Buy when the fast average crosses above the slow one; sell on the reverse."""
from __future__ import annotations

from datetime import date

from backtest.data import PriceHistory
from backtest.models import Order, Side
from backtest.strategy import PortfolioSnapshot, Strategy


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


class SmaCrossover(Strategy):
    name = "sma_crossover"

    def __init__(
        self, fast: int = 20, slow: int = 50, position_pct: float = 0.10
    ) -> None:
        if fast < 1 or slow <= fast:
            raise ValueError("Need 1 <= fast < slow")
        if not 0 < position_pct <= 1:
            raise ValueError("position_pct must be above 0 and at most 1")
        self.fast = fast
        self.slow = slow
        self.position_pct = position_pct

    def on_close(
        self, day: date, history: PriceHistory, portfolio: PortfolioSnapshot
    ) -> list[Order]:
        orders: list[Order] = []
        for symbol in history.symbols:  # sorted, so results are repeatable
            last = history.last_bar(symbol)
            if last is None or last.date != day:
                continue  # no bar today (halted or not yet listed)

            closes = history.closes(symbol, self.slow + 1)
            if len(closes) < self.slow + 1:
                continue  # not enough history yet

            fast_now = _mean(closes[-self.fast:])
            slow_now = _mean(closes[-self.slow:])
            fast_prev = _mean(closes[-self.fast - 1:-1])
            slow_prev = _mean(closes[-self.slow - 1:-1])
            held = portfolio.holdings.get(symbol, 0)

            if fast_prev <= slow_prev and fast_now > slow_now and held == 0:
                budget = min(portfolio.equity * self.position_pct, portfolio.cash)
                quantity = int(budget // last.close)
                if quantity > 0:
                    orders.append(Order(symbol, Side.BUY, quantity, day))
            elif fast_prev >= slow_prev and fast_now < slow_now and held > 0:
                orders.append(Order(symbol, Side.SELL, held, day))
        return orders