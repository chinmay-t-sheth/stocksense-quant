"""Turns checked price rows into engine Bars, using adjusted prices."""
from __future__ import annotations

from backtest.models import Bar


def rows_to_bars(symbol: str, rows: list[dict]) -> list[Bar]:
    """Scale open/high/low by the adjustment factor (adj_close / close).

    Volume is passed through unchanged; Yahoo's volume treatment around splits
    is not verified, which is part of why the volume cap is only approximate.
    """
    bars = []
    for row in rows:
        factor = row["adj_close"] / row["close"]
        bars.append(Bar(
            symbol=symbol,
            date=row["date"],
            open=row["open"] * factor,
            high=row["high"] * factor,
            low=row["low"] * factor,
            close=row["adj_close"],
            volume=row["volume"],
        ))
    return bars