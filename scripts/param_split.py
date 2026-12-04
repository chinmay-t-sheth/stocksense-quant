"""Parameter test with rules fixed in advance: pick on 2020-2023, judge on 2024+.

Test results are printed only for the training winner and for the 20/50
baseline, so a test result cannot influence the choice.
"""
from datetime import date
from itertools import product

from backtest.engine import BacktestEngine
from backtest.metrics import build_report, buy_and_hold_curve
from backtest.strategies.sma_crossover import SmaCrossover
from database import SessionLocal
from price_store import load_price_data

CASH = 1_000_000
TRAIN = (date(2020, 1, 1), date(2023, 12, 31))
TEST = (date(2024, 1, 1), None)
FASTS = (10, 20, 30)
SLOWS = (50, 100, 200)
BASELINE = (20, 50)


def evaluate(data, fast, slow, window):
    start, end = window
    result = BacktestEngine(
        data, SmaCrossover(fast=fast, slow=slow), initial_cash=CASH
    ).run(start=start, end=end)
    benchmark = buy_and_hold_curve(data, [d for d, _ in result.equity_curve], CASH)
    return build_report(result, benchmark)


def pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def row(label, r):
    sharpe = "n/a" if r.sharpe is None else f"{r.sharpe:.2f}"
    return (f"{label:<9}{pct(r.total_return):>10}{pct(r.cagr):>9}{pct(r.max_drawdown):>9}"
            f"{sharpe:>8}{r.trade_count:>8}{pct(r.benchmark_total_return):>10}")


HEADER = f"{'fast/slow':<9}{'Return':>10}{'CAGR':>9}{'MaxDD':>9}{'Sharpe':>8}{'Trades':>8}{'Bench':>10}"

with SessionLocal() as db:
    data = load_price_data(db)

combos = [(f, s) for f, s in product(FASTS, SLOWS) if f < s]
print(f"Trying {len(combos)} combinations on {TRAIN[0]} to {TRAIN[1]} (training only)")
train = {c: evaluate(data, *c, TRAIN) for c in combos}

ranked = sorted(
    combos,
    key=lambda c: train[c].sharpe if train[c].sharpe is not None else float("-inf"),
    reverse=True,
)
print()
print(HEADER)
for c in ranked:
    print(row(f"{c[0]}/{c[1]}", train[c]))

winner = ranked[0]
print()
print(f"Winner by training Sharpe: {winner[0]}/{winner[1]}")

print()
print(f"TEST window {TEST[0]} to today (never used for choosing)")
print(HEADER)
for c in dict.fromkeys([winner, BASELINE]):   # winner, then 20/50 if different
    print(row(f"{c[0]}/{c[1]}", evaluate(data, *c, TEST)))
print()
print(f"{len(combos)} combinations were tried; the more tried, the likelier a lucky winner.")
