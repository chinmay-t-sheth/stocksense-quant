"""Independent reference implementation cross-check.

Re-implements SMA signals, next-open fills, NSE delivery costs, proportional
cash funding, portfolio accounting and performance metrics from scratch using
plain Python and pandas, without importing any execution logic from `backtest`.
Asserts that BacktestEngine and build_report match the independent simulator.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import pandas as pd
import pytest

from backtest.broker import Broker
from backtest.costs import CostModel
from backtest.data import PriceData
from backtest.engine import BacktestEngine
from backtest.metrics import build_report, buy_and_hold_curve
from backtest.models import Bar
from backtest.strategies.sma_crossover import SmaCrossover


def _independent_costs(side: str, value: float, zero_costs: bool = False) -> float:
    if zero_costs:
        return 0.0
    stt = value * 0.001
    stamp = value * 0.00015 if side == "BUY" else 0.0
    exchange = value * 0.0000307
    sebi = value * 0.000001
    ipft = value * 0.000000001
    gst = 0.18 * (exchange + sebi + ipft)
    dp = 15.34 if side == "SELL" else 0.0
    return stt + stamp + exchange + sebi + ipft + gst + dp


def _independent_run(
    raw_rows: list[dict],
    start: date,
    end: date | None = None,
    initial_cash: float = 1_000_000.0,
    fast: int = 5,
    slow: int = 15,
    position_pct: float = 0.25,
    slippage_bps: float = 5.0,
    max_volume_pct: float = 0.10,
    zero_costs: bool = False,
) -> dict:
    """Independent pandas + plain-ledger simulator."""
    df = pd.DataFrame(raw_rows).sort_values(["symbol", "date"])
    symbols = sorted(df["symbol"].unique())
    by_symbol = {sym: grp.set_index("date") for sym, grp in df.groupby("symbol")}

    all_days = sorted(df["date"].unique())
    run_days = [d for d in all_days if d >= start and (end is None or d <= end)]

    cash = initial_cash
    holdings: dict[str, dict] = {}  # symbol -> {qty, avg_cost, opened_on}
    last_close: dict[str, float] = {}
    pending_orders: list[dict] = []
    fills: list[dict] = []
    closed_trades: list[dict] = []
    equity_curve: list[tuple[date, float]] = []
    cash_curve: list[tuple[date, float]] = []
    rejections = 0

    slip = slippage_bps / 10_000.0

    for day in run_days:
        # 1a. Execute sells at today's open
        for order in [o for o in pending_orders if o["side"] == "SELL"]:
            sym = order["symbol"]
            sym_df = by_symbol[sym]
            if day not in sym_df.index:
                rejections += 1
                continue
            row = sym_df.loc[day]
            if row["volume"] <= 0:
                rejections += 1
                continue
            held_qty = holdings.get(sym, {}).get("qty", 0)
            if order["qty"] > held_qty:
                rejections += 1
                continue
            qty = min(order["qty"], int(row["volume"] * max_volume_pct))
            if qty <= 0:
                rejections += 1
                continue
            fill_price = float(row["open"]) * (1.0 - slip)
            gross = qty * fill_price
            costs = _independent_costs("SELL", gross, zero_costs=zero_costs)
            cash += gross - costs

            pos = holdings[sym]
            pnl = (gross - costs) - (qty * pos["avg_cost"])
            closed_trades.append({
                "symbol": sym,
                "quantity": qty,
                "entry_date": pos["opened_on"],
                "exit_date": day,
                "avg_cost": pos["avg_cost"],
                "exit_price": fill_price,
                "pnl": pnl,
            })
            pos["qty"] -= qty
            if pos["qty"] == 0:
                del holdings[sym]
            fills.append({
                "symbol": sym,
                "side": "SELL",
                "quantity": qty,
                "price": fill_price,
                "costs": costs,
                "filled_on": day,
            })

        # 1b. Plan buys and share cash proportionally if needed
        buy_quotes = []
        for order in [o for o in pending_orders if o["side"] == "BUY"]:
            sym = order["symbol"]
            sym_df = by_symbol[sym]
            if day not in sym_df.index:
                rejections += 1
                continue
            row = sym_df.loc[day]
            if row["volume"] <= 0:
                rejections += 1
                continue
            qty = min(order["qty"], int(row["volume"] * max_volume_pct))
            if qty <= 0:
                rejections += 1
                continue
            fill_price = float(row["open"]) * (1.0 + slip)
            costs = _independent_costs("BUY", qty * fill_price, zero_costs=zero_costs)
            buy_quotes.append({
                "symbol": sym,
                "qty": qty,
                "price": fill_price,
                "costs": costs,
                "needed": qty * fill_price + costs,
            })

        total_needed = math.fsum(q["needed"] for q in buy_quotes)
        if total_needed > cash:
            if cash <= 0:
                buy_quotes = []
            else:
                factor = cash / total_needed
                scaled = []
                for _ in range(50):
                    attempt = []
                    for q in buy_quotes:
                        n = math.floor(q["qty"] * factor)
                        if n > 0:
                            c = _independent_costs("BUY", n * q["price"], zero_costs=zero_costs)
                            attempt.append({**q, "qty": n, "costs": c, "needed": n * q["price"] + c})
                        else:
                            attempt.append(None)
                    spent = math.fsum(a["needed"] for a in attempt if a is not None)
                    if spent <= cash:
                        scaled = attempt
                        break
                    factor *= 0.999
                for item in scaled:
                    if item is None:
                        rejections += 1
                buy_quotes = [item for item in scaled if item is not None]

        for q in buy_quotes:
            sym = q["symbol"]
            outlay = q["qty"] * q["price"] + q["costs"]
            cash -= outlay
            if sym not in holdings:
                holdings[sym] = {
                    "qty": q["qty"],
                    "avg_cost": outlay / q["qty"],
                    "opened_on": day,
                }
            else:
                pos = holdings[sym]
                total_cost = pos["avg_cost"] * pos["qty"] + outlay
                pos["qty"] += q["qty"]
                pos["avg_cost"] = total_cost / pos["qty"]
            fills.append({
                "symbol": sym,
                "side": "BUY",
                "quantity": q["qty"],
                "price": q["price"],
                "costs": q["costs"],
                "filled_on": day,
            })

        pending_orders = []

        # 2. Update last known closes up to `day` and value portfolio
        for sym in symbols:
            sym_df = by_symbol[sym]
            up_to = sym_df[sym_df.index <= day]
            if not up_to.empty:
                last_close[sym] = float(up_to["close"].iloc[-1])

        mkt_val = sum(pos["qty"] * last_close[sym] for sym, pos in holdings.items())
        equity = cash + mkt_val
        equity_curve.append((day, equity))
        cash_curve.append((day, cash))

        # 3. Generate SMA crossover signals for tomorrow
        for sym in symbols:
            sym_df = by_symbol[sym]
            if day not in sym_df.index:
                continue
            closes = sym_df.loc[sym_df.index <= day, "close"]
            if len(closes) < slow + 1:
                continue
            fast_series = closes.rolling(fast).mean()
            slow_series = closes.rolling(slow).mean()
            fast_now = float(fast_series.iloc[-1])
            slow_now = float(slow_series.iloc[-1])
            fast_prev = float(fast_series.iloc[-2])
            slow_prev = float(slow_series.iloc[-2])
            held_qty = holdings.get(sym, {}).get("qty", 0)

            if fast_prev <= slow_prev and fast_now > slow_now and held_qty == 0:
                budget = min(equity * position_pct, cash)
                qty = int(budget // float(closes.iloc[-1]))
                if qty > 0:
                    pending_orders.append({"symbol": sym, "side": "BUY", "qty": qty})
            elif fast_prev >= slow_prev and fast_now < slow_now and held_qty > 0:
                pending_orders.append({"symbol": sym, "side": "SELL", "qty": held_qty})

    # Compute summary metrics independently
    eq_vals = [v for _, v in equity_curve]
    total_ret = eq_vals[-1] / eq_vals[0] - 1.0
    peak = eq_vals[0]
    max_dd = 0.0
    for v in eq_vals:
        peak = max(peak, v)
        max_dd = max(max_dd, (peak - v) / peak)

    daily_rets = pd.Series(eq_vals).pct_change().dropna()
    sharpe = (
        float(daily_rets.mean() / daily_rets.std(ddof=1) * math.sqrt(252))
        if len(daily_rets) >= 2 and daily_rets.std(ddof=1) >= 1e-12
        else None
    )

    wins = [t["pnl"] / (t["avg_cost"] * t["quantity"]) for t in closed_trades if t["pnl"] > 0]
    losses = [t["pnl"] / (t["avg_cost"] * t["quantity"]) for t in closed_trades if t["pnl"] < 0]
    avg_win = sum(wins) / len(wins) if wins else None
    avg_loss = sum(losses) / len(losses) if losses else None
    payoff = avg_win / abs(avg_loss) if avg_win is not None and avg_loss is not None else None
    win_rate = sum(1 for t in closed_trades if t["pnl"] > 0) / len(closed_trades) if closed_trades else None

    total_costs = sum(f["costs"] for f in fills)
    traded_value = sum(f["quantity"] * f["price"] for f in fills)
    turnover = traded_value / (sum(eq_vals) / len(eq_vals))
    avg_exposure = sum(
        1.0 - c / e if e > 0 else 0.0
        for (_, c), (_, e) in zip(cash_curve, equity_curve)
    ) / len(equity_curve)

    # Equal-weight benchmark
    first_day = run_days[0]
    bench_syms = [s for s in symbols if not by_symbol[s][by_symbol[s].index <= first_day].empty]
    alloc = initial_cash / len(bench_syms)
    bench_shares = {
        s: alloc / float(by_symbol[s].loc[by_symbol[s].index <= first_day, "close"].iloc[-1])
        for s in bench_syms
    }
    bench_vals = []
    for d in run_days:
        val = sum(
            bench_shares[s] * float(by_symbol[s].loc[by_symbol[s].index <= d, "close"].iloc[-1])
            for s in bench_syms
        )
        bench_vals.append(val)
    bench_ret = bench_vals[-1] / bench_vals[0] - 1.0
    b_peak = bench_vals[0]
    bench_dd = 0.0
    for v in bench_vals:
        b_peak = max(b_peak, v)
        bench_dd = max(bench_dd, (b_peak - v) / b_peak)

    return {
        "equity_curve": equity_curve,
        "cash_curve": cash_curve,
        "fills": fills,
        "closed_trades": closed_trades,
        "rejections": rejections,
        "total_return": total_ret,
        "max_drawdown": max_dd,
        "sharpe": sharpe,
        "win_rate": win_rate,
        "average_win": avg_win,
        "average_loss": avg_loss,
        "payoff_ratio": payoff,
        "total_costs": total_costs,
        "turnover": turnover,
        "average_exposure": avg_exposure,
        "benchmark_total_return": bench_ret,
        "benchmark_max_drawdown": bench_dd,
        "excess_return": total_ret - bench_ret,
    }


def _make_synthetic_rows(skip_symbol_day: tuple[str, int] | None = None) -> list[dict]:
    """Generate 5 oscillating/trending stocks over 260 weekdays."""
    start = date(2024, 1, 1)
    configs = [
        ("AAA", 100.0, 0.0, 0.0005, 800_000.0),
        ("BBB", 220.0, 1.2, 0.0003, 500_000.0),
        ("CCC", 75.0, 2.5, 0.0006, 1_200_000.0),
        ("DDD", 150.0, 4.0, -0.0002, 2_000.0),  # low volume triggers partial caps
        ("EEE", 310.0, 5.1, 0.0004, 600_000.0),
    ]
    rows = []
    for sym, base, phase, drift, volume in configs:
        trading_idx = 0
        for i in range(370):
            d = start + timedelta(days=i)
            if d.weekday() >= 5:
                continue
            if skip_symbol_day == (sym, trading_idx):
                trading_idx += 1
                continue
            close = round(base * (1.0 + drift * trading_idx) * (1.0 + 0.14 * math.sin(trading_idx / 11.0 + phase)), 2)
            open_p = round(close * (1.0 + 0.003 * math.cos(trading_idx)), 2)
            high_p = round(max(open_p, close) * 1.01, 2)
            low_p = round(min(open_p, close) * 0.99, 2)
            rows.append({
                "symbol": sym,
                "date": d,
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close,
                "volume": volume,
            })
            trading_idx += 1
    return rows


@pytest.mark.parametrize("zero_costs,position_pct", [(False, 0.25), (False, 0.60), (True, 0.35)])
def test_engine_and_report_match_independent_implementation(zero_costs, position_pct):
    raw_rows = _make_synthetic_rows(skip_symbol_day=("BBB", 45))
    bars = [
        Bar(r["symbol"], r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"])
        for r in raw_rows
    ]
    data = PriceData(bars)
    start = data.trading_days[25]
    initial_cash = 250_000.0

    ref = _independent_run(
        raw_rows,
        start=start,
        initial_cash=initial_cash,
        fast=5,
        slow=15,
        position_pct=position_pct,
        slippage_bps=5.0,
        max_volume_pct=0.10,
        zero_costs=zero_costs,
    )

    broker = Broker(
        cost_model=CostModel.zero() if zero_costs else CostModel(),
        slippage_bps=5.0,
        max_volume_pct=0.10,
    )
    result = BacktestEngine(
        data,
        SmaCrossover(fast=5, slow=15, position_pct=position_pct),
        broker=broker,
        initial_cash=initial_cash,
    ).run(start=start)
    bench = buy_and_hold_curve(data, [d for d, _ in result.equity_curve], initial_cash)
    report = build_report(result, bench)

    # Sanity check: the scenario actually exercised trades, multiple stocks, and rejections/caps
    assert len(result.fills) >= 20
    assert len(result.closed_trades) >= 10

    assert [d for d, _ in result.equity_curve] == [d for d, _ in ref["equity_curve"]]
    assert [e for _, e in result.equity_curve] == pytest.approx(
        [e for _, e in ref["equity_curve"]], rel=1e-9, abs=1e-6
    )
    assert [c for _, c in result.cash_curve] == pytest.approx(
        [c for _, c in ref["cash_curve"]], rel=1e-9, abs=1e-6
    )

    assert len(result.fills) == len(ref["fills"])
    for f_eng, f_ref in zip(result.fills, ref["fills"]):
        assert (f_eng.symbol, f_eng.side.value, f_eng.quantity, f_eng.filled_on) == (
            f_ref["symbol"], f_ref["side"], f_ref["quantity"], f_ref["filled_on"]
        )
        assert f_eng.price == pytest.approx(f_ref["price"], rel=1e-12)
        assert f_eng.costs == pytest.approx(f_ref["costs"], rel=1e-9, abs=1e-9)

    assert len(result.closed_trades) == len(ref["closed_trades"])
    for t_eng, t_ref in zip(result.closed_trades, ref["closed_trades"]):
        assert (t_eng.symbol, t_eng.quantity, t_eng.entry_date, t_eng.exit_date) == (
            t_ref["symbol"], t_ref["quantity"], t_ref["entry_date"], t_ref["exit_date"]
        )
        assert t_eng.pnl == pytest.approx(t_ref["pnl"], rel=1e-9, abs=1e-6)

    assert report.rejected_orders == ref["rejections"]
    assert report.total_return == pytest.approx(ref["total_return"], rel=1e-9)
    assert report.max_drawdown == pytest.approx(ref["max_drawdown"], rel=1e-9)
    assert report.sharpe == pytest.approx(ref["sharpe"], rel=1e-9)
    assert report.win_rate == pytest.approx(ref["win_rate"], rel=1e-9)
    assert report.average_win == pytest.approx(ref["average_win"], rel=1e-9)
    assert report.average_loss == pytest.approx(ref["average_loss"], rel=1e-9)
    assert report.payoff_ratio == pytest.approx(ref["payoff_ratio"], rel=1e-9)
    assert report.total_costs == pytest.approx(ref["total_costs"], rel=1e-9)
    assert report.turnover == pytest.approx(ref["turnover"], rel=1e-9)
    assert report.average_exposure == pytest.approx(ref["average_exposure"], rel=1e-9)
    assert report.benchmark_total_return == pytest.approx(ref["benchmark_total_return"], rel=1e-9)
    assert report.benchmark_max_drawdown == pytest.approx(ref["benchmark_max_drawdown"], rel=1e-9)
    assert report.excess_return == pytest.approx(ref["excess_return"], rel=1e-9)
