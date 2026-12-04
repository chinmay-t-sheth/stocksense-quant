"""Where does the benchmark's gain come from, and where does the strategy lag it?

Read-only diagnostic: same data, window and starting cash as run_backtest.py.
"""
from datetime import date
from statistics import mean, median

from backtest.engine import BacktestEngine
from backtest.strategies.sma_crossover import SmaCrossover
from database import SessionLocal
from price_store import load_price_data

START = date(2020, 1, 1)
CASH = 1_000_000

with SessionLocal() as db:
    data = load_price_data(db)

result = BacktestEngine(data, SmaCrossover(), initial_cash=CASH).run(start=START)
first_day, last_day = result.equity_curve[0][0], result.equity_curve[-1][0]
first, last = data.as_of(first_day), data.as_of(last_day)

held = [s for s in data.symbols if first.last_bar(s) is not None]
allocation = CASH / len(held)

closed_pnl: dict[str, float] = {}
for t in result.closed_trades:
    closed_pnl[t.symbol] = closed_pnl.get(t.symbol, 0.0) + t.pnl

rows = []   # (symbol, benchmark return or None, benchmark gain, strategy gain)
for s in data.symbols:
    ret = None
    bench_gain = 0.0
    if s in held:
        ret = last.last_bar(s).close / first.last_bar(s).close - 1
        bench_gain = allocation * ret
    pos = result.open_positions.get(s)
    open_pnl = pos.quantity * (last.last_bar(s).close - pos.avg_cost) if pos else 0.0
    rows.append((s, ret, bench_gain, closed_pnl.get(s, 0.0) + open_pnl))

print(f"Window {first_day} to {last_day}; benchmark holds {len(held)} stocks, "
      f"{allocation:,.0f} each")
print()

bench_rows = sorted((r for r in rows if r[1] is not None), key=lambda r: -r[2])
returns = [r[1] for r in bench_rows]
total_gain = sum(r[2] for r in bench_rows)
print(f"Benchmark total return {total_gain / CASH * 100:.2f}% (should match run_backtest)")
print(f"Mean stock return {mean(returns) * 100:.1f}% | median {median(returns) * 100:.1f}% | "
      f"{sum(1 for x in returns if x > mean(returns))} of {len(returns)} beat the mean")
top5 = sum(r[2] for r in bench_rows[:5])
print(f"Top 5 stocks make {top5 / total_gain * 100:.0f}% of the benchmark gain; "
      f"without them the other {len(bench_rows) - 5} return "
      f"{(total_gain - top5) / (CASH * (len(bench_rows) - 5) / len(bench_rows)) * 100:.1f}%")
print(f"Losers: {sum(1 for x in returns if x < 0)} stocks fell over the window")

print()
print(f"{'Symbol':<12}{'Buy&hold ret':>13}{'B&H gain':>12}{'Strategy gain':>15}{'Strat - B&H':>13}")
for s, ret, bench, strat in bench_rows[:10]:
    print(f"{s:<12}{ret * 100:>12.1f}%{bench:>12,.0f}{strat:>15,.0f}{strat - bench:>13,.0f}")

print()
print("Strategy beat buy-and-hold on",
      sum(1 for r in bench_rows if r[3] > r[2]), "of", len(bench_rows), "stocks")
print("Biggest shortfalls (strategy - buy-and-hold):")
for s, ret, bench, strat in sorted(bench_rows, key=lambda r: r[3] - r[2])[:5]:
    print(f"  {s:<12}{strat - bench:>12,.0f}   (B&H {ret * 100:.1f}%)")
print("Biggest wins over buy-and-hold:")
for s, ret, bench, strat in sorted(bench_rows, key=lambda r: r[2] - r[3])[:5]:
    print(f"  {s:<12}{strat - bench:>12,.0f}   (B&H {ret * 100:.1f}%)")

strategy_total = sum(r[3] for r in rows)
print()
print(f"Reconciliation: per-stock strategy gain {strategy_total:,.2f} vs "
      f"final equity - cash {result.final_equity - CASH:,.2f}; "
      f"difference {strategy_total - (result.final_equity - CASH):,.2f}")
