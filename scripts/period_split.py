"""Is the result steady, or does it come from one stretch? Same strategy, one
calendar year at a time, each year starting fully in cash."""
from datetime import date

from backtest.engine import BacktestEngine
from backtest.metrics import build_report, buy_and_hold_curve
from backtest.strategies.sma_crossover import SmaCrossover
from database import SessionLocal
from price_store import load_price_data

CASH = 1_000_000
FIRST_YEAR = 2020

with SessionLocal() as db:
    data = load_price_data(db)
last_year = data.trading_days[-1].year

print(f"{'Year':<7}{'Strategy':>10}{'Bench':>10}{'Excess':>10}"
      f"{'StratDD':>10}{'BenchDD':>10}{'Sharpe':>8}{'Trades':>8}")
for year in range(FIRST_YEAR, last_year + 1):
    result = BacktestEngine(data, SmaCrossover(), initial_cash=CASH).run(
        start=date(year, 1, 1), end=date(year, 12, 31)
    )
    benchmark = buy_and_hold_curve(data, [d for d, _ in result.equity_curve], CASH)
    r = build_report(result, benchmark)
    sharpe = "n/a" if r.sharpe is None else f"{r.sharpe:.2f}"
    label = f"{year}*" if year == last_year else str(year)
    print(f"{label:<7}{r.total_return * 100:>9.1f}%{r.benchmark_total_return * 100:>9.1f}%"
          f"{r.excess_return * 100:>9.1f}%{r.max_drawdown * 100:>9.1f}%"
          f"{r.benchmark_max_drawdown * 100:>9.1f}%{sharpe:>8}{r.trade_count:>8}")
print("* partial year. Each year starts flat in cash, so early weeks are "
      "under-invested; the benchmark is fully invested from day one.")
