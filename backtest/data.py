"""Price tables for the engine, with look-ahead protection built in.

Memory only. Downloading and storing prices is a separate, later layer.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import date
from typing import Iterable

from backtest.models import Bar


class PriceData:
    def __init__(self, bars: Iterable[Bar]) -> None:
        grouped: dict[str, list[Bar]] = defaultdict(list)
        for bar in bars:
            grouped[bar.symbol].append(bar)
        if not grouped:
            raise ValueError("PriceData needs at least one bar")

        self._bars: dict[str, list[Bar]] = {}
        self._dates: dict[str, list[date]] = {}
        for symbol, items in grouped.items():
            items.sort(key=lambda b: b.date)
            dates = [b.date for b in items]
            if len(set(dates)) != len(dates):
                raise ValueError(f"{symbol} has more than one bar for the same date")
            self._bars[symbol] = items
            self._dates[symbol] = dates

    @property
    def symbols(self) -> list[str]:
        return sorted(self._bars)

    @property
    def trading_days(self) -> list[date]:
        return sorted({d for dates in self._dates.values() for d in dates})

    def bar_on(self, symbol: str, day: date) -> Bar | None:
        """The bar for exactly this day, or None if the stock did not trade."""
        dates = self._dates[symbol]  # KeyError for an unknown symbol
        i = bisect_right(dates, day)
        if i and dates[i - 1] == day:
            return self._bars[symbol][i - 1]
        return None

    def as_of(self, day: date) -> "PriceHistory":
        """A view of the past up to and including `day`. Nothing later."""
        return PriceHistory(self, day)


class PriceHistory:
    """What a strategy is allowed to see on a given day."""

    def __init__(self, data: PriceData, day: date) -> None:
        self._data = data
        self.day = day

    @property
    def symbols(self) -> list[str]:
        return self._data.symbols

    def bars(self, symbol: str, n: int | None = None) -> list[Bar]:
        """Bars up to today; the last `n` of them if n is given. A new list."""
        if n is not None and n <= 0:
            raise ValueError("n must be positive")
        items = self._data._bars[symbol]  # KeyError for an unknown symbol
        end = bisect_right(self._data._dates[symbol], self.day)
        start = 0 if n is None else max(0, end - n)
        return items[start:end]

    def closes(self, symbol: str, n: int | None = None) -> list[float]:
        return [bar.close for bar in self.bars(symbol, n)]

    def last_bar(self, symbol: str) -> Bar | None:
        items = self.bars(symbol, 1)
        return items[0] if items else None