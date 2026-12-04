"""Turns a BacktestResult into a performance report.

Pure arithmetic on the equity curve and trade list. No network, no database.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date

from backtest.data import PriceData
from backtest.engine import BacktestResult
from backtest.models import ClosedTrade

TRADING_DAYS_PER_YEAR = 252      # a common convention, not an exact count
MIN_TRADES_FOR_CONFIDENCE = 30
MIN_DAYS_FOR_CAGR = 365


def total_return(values: list[float]) -> float:
    if len(values) < 2:
        raise ValueError("Need at least two values")
    if values[0] <= 0:
        raise ValueError("Starting value must be positive")
    return values[-1] / values[0] - 1


def cagr(
    start_value: float, end_value: float, start: date, end: date
) -> float | None:
    """Compound yearly growth rate; None when the period has no length."""
    days = (end - start).days
    if days <= 0 or start_value <= 0 or end_value <= 0:
        return None
    return (end_value / start_value) ** (365.25 / days) - 1


def max_drawdown(values: list[float]) -> float:
    """Largest fall from a running peak, as a positive fraction (0.2 = 20%)."""
    if not values:
        raise ValueError("Need at least one value")
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak)
    return worst


def daily_returns(values: list[float]) -> list[float]:
    return [b / a - 1 for a, b in zip(values, values[1:])]


def sharpe_ratio(
    returns: list[float],
    risk_free_annual: float = 0.0,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float | None:
    """Annualised (mean excess return / sample standard deviation)."""
    if len(returns) < 2:
        return None
    spread = statistics.stdev(returns)
    if spread < 1e-12:
        return None
    risk_free_per_period = risk_free_annual / periods_per_year
    excess = [r - risk_free_per_period for r in returns]
    return statistics.mean(excess) / spread * math.sqrt(periods_per_year)


def buy_and_hold_curve(
    data: PriceData, days: list[date], initial_cash: float
) -> list[tuple[date, float]]:
    """Equal-weight buy-and-hold of every stock that has a price on or before
    the first day. Fractional shares, no costs, bought at the first day's close.
    """
    if not days:
        raise ValueError("days must not be empty")
    first = data.as_of(days[0])
    chosen = [s for s in data.symbols if first.last_bar(s) is not None]
    if not chosen:
        raise ValueError("No stock has price data on or before the first day")
    allocation = initial_cash / len(chosen)
    shares = {s: allocation / first.last_bar(s).close for s in chosen}

    curve = []
    for day in days:
        history = data.as_of(day)
        value = sum(shares[s] * history.last_bar(s).close for s in chosen)
        curve.append((day, value))
    return curve


def trade_return(trade: ClosedTrade) -> float:
    """One closed trade's result (after costs) as a fraction of what was paid."""
    return trade.pnl / (trade.avg_cost * trade.quantity)


def win_loss_stats(
    trades: list[ClosedTrade],
) -> tuple[float | None, float | None, float | None]:
    """(average win, average loss, payoff ratio), as returns per trade.

    The average loss is negative. The payoff ratio is average win divided by
    the size of the average loss. A trade with exactly zero result is in
    neither average. Any figure with nothing to average is None.
    """
    wins = [trade_return(t) for t in trades if t.pnl > 0]
    losses = [trade_return(t) for t in trades if t.pnl < 0]
    average_win = sum(wins) / len(wins) if wins else None
    average_loss = sum(losses) / len(losses) if losses else None
    payoff = (
        average_win / abs(average_loss)
        if average_win is not None and average_loss is not None
        else None
    )
    return average_win, average_loss, payoff


@dataclass
class PerformanceReport:
    strategy_name: str
    start: date
    end: date
    period_days: int
    initial_equity: float
    final_equity: float
    total_return: float
    cagr: float | None
    max_drawdown: float
    sharpe: float | None
    risk_free_annual: float
    trade_count: int
    win_rate: float | None
    total_costs: float
    total_traded_value: float
    turnover: float
    rejected_orders: int
    benchmark_total_return: float | None
    excess_return: float | None
    average_exposure: float | None
    benchmark_max_drawdown: float | None = None
    average_win: float | None = None
    average_loss: float | None = None
    payoff_ratio: float | None = None
    warnings: list[str] = field(default_factory=list)


def build_report(
    result: BacktestResult,
    benchmark_curve: list[tuple[date, float]] | None = None,
    risk_free_annual: float = 0.0,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> PerformanceReport:
    curve = result.equity_curve
    if len(curve) < 2:
        raise ValueError("Need at least two trading days to build a report")

    values = [v for _, v in curve]
    period_days = (curve[-1][0] - curve[0][0]).days
    ret = total_return(values)

    trades = result.closed_trades
    trade_count = len(trades)
    win_rate = (
        sum(1 for t in trades if t.pnl > 0) / trade_count if trade_count else None
    )

    traded_value = sum(f.gross_value for f in result.fills)
    average_equity = sum(values) / len(values)

    benchmark_ret = (
        total_return([v for _, v in benchmark_curve]) if benchmark_curve else None
    )
    benchmark_dd = (
        max_drawdown([v for _, v in benchmark_curve]) if benchmark_curve else None
    )
    average_win, average_loss, payoff = win_loss_stats(trades)
    exposure = None
    if result.cash_curve:
        shares_in_stocks = [
            1 - cash / equity if equity > 0 else 0.0
            for (_, cash), (_, equity) in zip(result.cash_curve, curve)
        ]
        exposure = sum(shares_in_stocks) / len(shares_in_stocks)
    warnings: list[str] = []
    if trade_count < MIN_TRADES_FOR_CONFIDENCE:
        warnings.append(
            f"Only {trade_count} closed trades; the result is statistically "
            f"weak (fewer than {MIN_TRADES_FOR_CONFIDENCE})."
        )
    if period_days < MIN_DAYS_FOR_CAGR:
        warnings.append(
            f"The test period is {period_days} days (under one year), "
            "so CAGR is not shown."
        )
    if result.rejections:
        warnings.append(
            f"{len(result.rejections)} order(s) were rejected "
            "(cash, volume or missing data)."
        )
    if result.dropped_orders:
        warnings.append(
            f"{len(result.dropped_orders)} order(s) placed on the last day never ran."
        )
    if result.open_positions:
        warnings.append(
            f"{len(result.open_positions)} position(s) still open; their "
            "unrealised result is in total return but not in win rate."
        )
    if exposure is not None and benchmark_curve and exposure < 0.8:
        warnings.append(
            f"Average exposure was {exposure * 100:.0f}%: the strategy held cash much "
            "of the time while the benchmark is fully invested, so the comparison "
            "is not like-for-like."
        )    

    return PerformanceReport(
        strategy_name=result.strategy_name,
        start=curve[0][0],
        end=curve[-1][0],
        period_days=period_days,
        initial_equity=values[0],
        final_equity=values[-1],
        total_return=ret,
        cagr=(
            cagr(values[0], values[-1], curve[0][0], curve[-1][0])
            if period_days >= MIN_DAYS_FOR_CAGR
            else None
        ),
        max_drawdown=max_drawdown(values),
        sharpe=sharpe_ratio(daily_returns(values), risk_free_annual, periods_per_year),
        risk_free_annual=risk_free_annual,
        trade_count=trade_count,
        win_rate=win_rate,
        total_costs=sum(f.costs for f in result.fills),
        total_traded_value=traded_value,
        turnover=traded_value / average_equity,
        rejected_orders=len(result.rejections),
        benchmark_total_return=benchmark_ret,
        excess_return=None if benchmark_ret is None else ret - benchmark_ret,
        average_exposure=exposure,
        benchmark_max_drawdown=benchmark_dd,
        average_win=average_win,
        average_loss=average_loss,
        payoff_ratio=payoff,
        warnings=warnings,
    )


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.2f}%"


def _num(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def format_report(r: PerformanceReport) -> str:
    lines = [
        f"Strategy        : {r.strategy_name}",
        f"Period          : {r.start} to {r.end} ({r.period_days} days)",
        f"Initial equity  : {r.initial_equity:,.2f}",
        f"Final equity    : {r.final_equity:,.2f}",
        f"Total return    : {_pct(r.total_return)}",
        f"CAGR            : {_pct(r.cagr)}",
        f"Max drawdown    : {_pct(r.max_drawdown)}",
        f"Sharpe ratio    : {_num(r.sharpe)} (risk-free {_pct(r.risk_free_annual)})",
        f"Closed trades   : {r.trade_count}",
        f"Win rate        : {_pct(r.win_rate)}",
        f"Avg win / loss  : {_pct(r.average_win)} / {_pct(r.average_loss)} per trade, after costs",
        f"Payoff ratio    : {_num(r.payoff_ratio)} (average win divided by average loss)",
        f"Costs paid      : {r.total_costs:,.2f}",
        f"Turnover        : {r.turnover:.2f}x average equity",
        f"Avg exposure    : {_pct(r.average_exposure)} of equity held in stocks",
        f"Rejected orders : {r.rejected_orders}",
        f"Benchmark return: {_pct(r.benchmark_total_return)} (equal-weight buy-and-hold, no costs)",
        f"Bench drawdown  : {_pct(r.benchmark_max_drawdown)}",
        f"Excess return   : {_pct(r.excess_return)}",
    ]
    if r.warnings:
        lines.append("Warnings:")
        lines.extend(f"  - {w}" for w in r.warnings)
    lines.append("A backtest is not evidence of future results.")
    return "\n".join(lines)