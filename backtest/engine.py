"""The daily loop that connects data, strategy, broker and portfolio.

Per day: (1) execute yesterday's orders at today's open, sells first, then
buys funded proportionally if cash is short; (2) value the wallet at today's
close; (3) record it; (4) ask the strategy for tomorrow's orders.
Deterministic: same inputs give the same result.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date

from backtest.broker import Broker, Quote
from backtest.data import PriceData
from backtest.funding import fund_buys
from backtest.models import ClosedTrade, Fill, Order, Rejection, Side
from backtest.portfolio import Portfolio, Position
from backtest.strategy import PortfolioSnapshot, Strategy


def symbol_priority(order: Order) -> object:
    """Default: orders run in alphabetical order. With proportional funding
    this only fixes the order fills are recorded in, not who gets funded."""
    return order.symbol


def seeded_priority(seed: int) -> Callable[[Order], object]:
    """A repeatable pseudo-random order, different on each day. Used to test
    how much a result depends on the order orders are processed in."""
    def key(order: Order) -> object:
        text = f"{seed}|{order.placed_on}|{order.symbol}"
        return hashlib.md5(text.encode()).hexdigest()
    return key


@dataclass
class BacktestResult:
    strategy_name: str
    initial_cash: float
    start: date
    end: date
    equity_curve: list[tuple[date, float]]   # (day, equity at that day's close)
    fills: list[Fill]
    closed_trades: list[ClosedTrade]
    rejections: list[Rejection]
    open_positions: dict[str, Position]      # still held at the end
    final_cash: float
    dropped_orders: list[Order]              # placed on the last day, never run
    cash_curve: list[tuple[date, float]] = field(default_factory=list)  # cash at each close

    @property
    def final_equity(self) -> float:
        return self.equity_curve[-1][1]


class BacktestEngine:
    def __init__(
        self,
        data: PriceData,
        strategy: Strategy,
        broker: Broker | None = None,
        initial_cash: float = 1_000_000.0,
        order_priority: Callable[[Order], object] = symbol_priority,
    ) -> None:
        self.data = data
        self.strategy = strategy
        self.broker = broker if broker is not None else Broker()
        self.initial_cash = initial_cash
        self.order_priority = order_priority

    def _requote(self, quote: Quote, shares: int) -> Quote | None:
        result = self.broker.plan(replace(quote.order, quantity=shares), quote.bar)
        return result if isinstance(result, Quote) else None

    def run(self, start: date | None = None, end: date | None = None) -> BacktestResult:
        """Run over trading days in [start, end]. History before `start` is
        still visible to the strategy, which is how indicators warm up."""
        days = [
            d for d in self.data.trading_days
            if (start is None or d >= start) and (end is None or d <= end)
        ]
        if not days:
            raise ValueError("No trading days in the requested range")

        known_symbols = set(self.data.symbols)
        portfolio = Portfolio(self.initial_cash)  # fresh each run
        pending: list[Order] = []
        fills: list[Fill] = []
        rejections: list[Rejection] = []
        equity_curve: list[tuple[date, float]] = []
        cash_curve: list[tuple[date, float]] = []

        for day in days:
            # 1a. Sells first, so their proceeds are available for buys.
            sells = sorted(
                (o for o in pending if o.side is Side.SELL), key=self.order_priority
            )
            for order in sells:
                bar = self.data.bar_on(order.symbol, day)
                if bar is None:
                    rejections.append(Rejection(order, "no bar on fill day", day))
                    continue
                result = self.broker.execute(
                    order, bar, portfolio.cash, portfolio.quantity(order.symbol)
                )
                if isinstance(result, Fill):
                    portfolio.apply_fill(result)
                    fills.append(result)
                else:
                    rejections.append(result)

            # 1b. Buys: price them all, then share cash out proportionally.
            buys = sorted(
                (o for o in pending if o.side is Side.BUY), key=self.order_priority
            )
            quotes: list[Quote] = []
            for order in buys:
                bar = self.data.bar_on(order.symbol, day)
                if bar is None:
                    rejections.append(Rejection(order, "no bar on fill day", day))
                    continue
                planned = self.broker.plan(order, bar)
                if isinstance(planned, Rejection):
                    rejections.append(planned)
                else:
                    quotes.append(planned)

            funded = fund_buys(quotes, portfolio.cash, self._requote)
            for quote, approved in zip(quotes, funded):
                if approved is None:
                    rejections.append(Rejection(
                        quote.order,
                        "insufficient cash: scaled to zero shares "
                        f"(cash shared across {len(quotes)} buys)",
                        day,
                    ))
                    continue
                result = self.broker.execute(
                    approved.order, approved.bar, portfolio.cash,
                    portfolio.quantity(approved.order.symbol),
                )
                if isinstance(result, Fill):
                    portfolio.apply_fill(result)
                    fills.append(result)
                else:
                    rejections.append(result)
            pending = []

            # 2. Value everything at today's close (carry the last close forward).
            history = self.data.as_of(day)
            prices = {
                symbol: history.last_bar(symbol).close
                for symbol in portfolio.positions
            }
            equity = portfolio.equity(prices)

            # 3. Record.
            equity_curve.append((day, equity))
            cash_curve.append((day, portfolio.cash))

            # 4. Ask the strategy for tomorrow's orders.
            snapshot = PortfolioSnapshot(
                cash=portfolio.cash,
                holdings={s: p.quantity for s, p in portfolio.positions.items()},
                equity=equity,
            )
            orders = self.strategy.on_close(day, history, snapshot)
            for order in orders:
                if order.placed_on != day:
                    raise ValueError(
                        f"{self.strategy.name}: order placed_on {order.placed_on} "
                        f"but today is {day}"
                    )
                if order.symbol not in known_symbols:
                    raise ValueError(
                        f"{self.strategy.name}: unknown symbol {order.symbol}"
                    )
            pending = list(orders)

        return BacktestResult(
            strategy_name=self.strategy.name,
            initial_cash=self.initial_cash,
            start=days[0],
            end=days[-1],
            equity_curve=equity_curve,
            fills=fills,
            closed_trades=list(portfolio.closed_trades),
            rejections=rejections,
            open_positions={s: replace(p) for s, p in portfolio.positions.items()},
            final_cash=portfolio.cash,
            dropped_orders=pending,
            cash_curve=cash_curve,
        )