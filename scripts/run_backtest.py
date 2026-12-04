"""Runs the SMA crossover on stored real prices. Read the warnings first."""
from collections import Counter
from datetime import date

from backtest.engine import BacktestEngine
from backtest.metrics import build_report, buy_and_hold_curve, format_report
from backtest.strategies.sma_crossover import SmaCrossover
from database import SessionLocal
from price_store import load_price_data

START = date(2020, 1, 1)   # earlier history is used only to warm up the averages

with SessionLocal() as db:
    data = load_price_data(db)
print(f"{len(data.symbols)} stocks loaded; {len(data.trading_days)} trading days "
      f"({data.trading_days[0]} to {data.trading_days[-1]})")

result = BacktestEngine(data, SmaCrossover(), initial_cash=1_000_000).run(start=START)
benchmark = buy_and_hold_curve(data, [d for d, _ in result.equity_curve], 1_000_000)

print()
print(format_report(build_report(result, benchmark)))

print()
reasons = Counter(r.reason.split(":")[0] for r in result.rejections)
print("Rejected orders by reason:", dict(reasons) if reasons else "none")
print("Orders filled:", len(result.fills), "| open positions at the end:",
      len(result.open_positions))