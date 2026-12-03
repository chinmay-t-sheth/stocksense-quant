"""How much does the result depend on which stock is funded first when cash is short?"""
import statistics
from datetime import date

from backtest.engine import BacktestEngine, seeded_priority
from backtest.metrics import build_report
from backtest.strategies.sma_crossover import SmaCrossover
from database import SessionLocal
from price_store import load_price_data

START = date(2020, 1, 1)
SEEDS = range(10)

with SessionLocal() as db:
    data = load_price_data(db)

runs = [("alphabetical", None)] + [(f"seed {s}", seeded_priority(s)) for s in SEEDS]
cagrs = []
for label, priority in runs:
    kwargs = {} if priority is None else {"order_priority": priority}
    result = BacktestEngine(data, SmaCrossover(), initial_cash=1_000_000, **kwargs).run(start=START)
    report = build_report(result)
    if priority is not None:
        cagrs.append(report.cagr)
    print(f"{label:13} CAGR {report.cagr * 100:6.2f}%  drawdown {report.max_drawdown * 100:5.2f}%  "
          f"Sharpe {report.sharpe:5.2f}  trades {report.trade_count:4d}  "
          f"rejected {report.rejected_orders:4d}")

print(f"\nRandom-order CAGR: min {min(cagrs) * 100:.2f}%  max {max(cagrs) * 100:.2f}%  "
      f"mean {statistics.mean(cagrs) * 100:.2f}%  stdev {statistics.stdev(cagrs) * 100:.2f}%")