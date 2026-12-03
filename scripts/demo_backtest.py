"""Runs the whole pipeline on made-up prices. The numbers mean nothing."""
import math
from datetime import date, timedelta

from backtest.data import PriceData
from backtest.engine import BacktestEngine
from backtest.metrics import build_report, buy_and_hold_curve, format_report
from backtest.models import Bar
from backtest.strategies.sma_crossover import SmaCrossover


def synthetic(symbol, base, phase, days=600):
    start = date(2023, 1, 2)
    bars = []
    for i in range(days):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        close = base * (1 + 0.0004 * i) * (1 + 0.12 * math.sin(i / 40 + phase))
        bars.append(Bar(symbol, d, close, close * 1.01, close * 0.99, close, 500_000))
    return bars


data = PriceData(
    synthetic("AAA", 100, 0.0) + synthetic("BBB", 250, 1.5) + synthetic("CCC", 60, 3.0)
)
result = BacktestEngine(data, SmaCrossover(), initial_cash=1_000_000).run(
    start=date(2023, 4, 1)   # earlier days are used only to warm up the averages
)
benchmark = buy_and_hold_curve(
    data, [d for d, _ in result.equity_curve], 1_000_000
)
print(format_report(build_report(result, benchmark)))