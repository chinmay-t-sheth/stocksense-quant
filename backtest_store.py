"""Running, saving, and loading backtest runs from the database."""
from __future__ import annotations

import json
import uuid
from datetime import date

from sqlalchemy import select

from backtest.broker import Broker
from backtest.costs import CostModel
from backtest.engine import BacktestEngine, BacktestResult
from backtest.metrics import PerformanceReport, build_report, buy_and_hold_curve
from backtest.strategies import build_strategy
from database import BacktestRun, BacktestTrade, utcnow
from price_store import load_price_data
from store import iso_utc


def _curve_payload(
    result: BacktestResult,
    benchmark_curve: list[tuple[date, float]] | None,
) -> list[dict]:
    cash_by_day = dict(result.cash_curve)
    bench_by_day = dict(benchmark_curve or ())
    points = []
    for day, equity in result.equity_curve:
        points.append({
            "date": day.isoformat(),
            "equity": round(equity, 2),
            "cash": round(cash_by_day[day], 2) if day in cash_by_day else None,
            "benchmark": round(bench_by_day[day], 2) if day in bench_by_day else None,
        })
    return points


def save_backtest(
    db,
    result: BacktestResult,
    report: PerformanceReport,
    *,
    params: dict,
    symbols_count: int,
    benchmark_curve: list[tuple[date, float]] | None = None,
    zero_costs: bool = False,
) -> str:
    """Persist one completed backtest run and its closed trades in a single transaction."""
    run_id = str(uuid.uuid4())
    warnings = list(report.warnings)
    if zero_costs:
        warnings.append("Zero-cost run: brokerage, taxes, and charges were turned off.")
    curve = _curve_payload(result, benchmark_curve)
    now = utcnow()
    try:
        db.add(BacktestRun(
            run_id=run_id,
            strategy_name=report.strategy_name,
            params=json.dumps(params, sort_keys=True),
            symbols_count=symbols_count,
            start_date=report.start,
            end_date=report.end,
            period_days=report.period_days,
            initial_cash=report.initial_equity,
            final_equity=report.final_equity,
            final_cash=result.final_cash,
            total_return=report.total_return,
            cagr=report.cagr,
            max_drawdown=report.max_drawdown,
            sharpe=report.sharpe,
            risk_free_annual=report.risk_free_annual,
            trade_count=report.trade_count,
            win_rate=report.win_rate,
            average_win=report.average_win,
            average_loss=report.average_loss,
            payoff_ratio=report.payoff_ratio,
            total_costs=report.total_costs,
            total_traded_value=report.total_traded_value,
            turnover=report.turnover,
            average_exposure=report.average_exposure,
            rejected_orders=report.rejected_orders,
            dropped_orders=len(result.dropped_orders),
            open_positions_count=len(result.open_positions),
            benchmark_total_return=report.benchmark_total_return,
            benchmark_max_drawdown=report.benchmark_max_drawdown,
            excess_return=report.excess_return,
            zero_costs=zero_costs,
            warnings=json.dumps(warnings),
            equity_curve=json.dumps(curve),
            created_at=now,
        ))
        if result.closed_trades:
            db.flush()
            db.execute(BacktestTrade.__table__.insert(), [
                {
                    "run_id": run_id,
                    "symbol": t.symbol,
                    "quantity": t.quantity,
                    "entry_date": t.entry_date,
                    "exit_date": t.exit_date,
                    "avg_cost": t.avg_cost,
                    "exit_price": t.exit_price,
                    "sell_costs": t.sell_costs,
                    "pnl": t.pnl,
                }
                for t in result.closed_trades
            ])
        db.commit()
    except Exception:
        db.rollback()
        raise
    return run_id


def execute_and_save(
    db,
    *,
    strategy_name: str = "sma_crossover",
    fast: int = 20,
    slow: int = 50,
    position_pct: float = 0.10,
    initial_cash: float = 1_000_000.0,
    start: date | None = None,
    end: date | None = None,
    symbols: list[str] | None = None,
    slippage_bps: float = 5.0,
    max_volume_pct: float = 0.10,
    zero_costs: bool = False,
    risk_free_annual: float = 0.0,
    save: bool = True,
) -> tuple[str | None, BacktestResult, PerformanceReport, list[tuple[date, float]]]:
    """Load stored daily prices, run a strategy, build its report, and optionally save it."""
    if start is not None and end is not None and start > end:
        raise ValueError("start date must not be after end date")
    if initial_cash <= 0:
        raise ValueError("initial_cash must be positive")
    if not 0.0 <= risk_free_annual <= 1.0:
        raise ValueError("risk_free_annual must be between 0 and 1")

    strategy, strategy_params = build_strategy(
        strategy_name, fast=fast, slow=slow, position_pct=position_pct
    )
    data = load_price_data(db, symbols)
    cost_model = CostModel.zero() if zero_costs else CostModel()
    broker = Broker(
        cost_model=cost_model,
        slippage_bps=slippage_bps,
        max_volume_pct=max_volume_pct,
    )
    result = BacktestEngine(data, strategy, broker=broker, initial_cash=initial_cash).run(
        start=start, end=end
    )
    days = [d for d, _ in result.equity_curve]
    benchmark_curve = buy_and_hold_curve(data, days, initial_cash)
    report = build_report(result, benchmark_curve, risk_free_annual=risk_free_annual)

    params = {
        **strategy_params,
        "slippage_bps": slippage_bps,
        "max_volume_pct": max_volume_pct,
        "zero_costs": zero_costs,
        "symbols": sorted(data.symbols) if symbols is not None else None,
    }
    run_id = (
        save_backtest(
            db,
            result,
            report,
            params=params,
            symbols_count=len(data.symbols),
            benchmark_curve=benchmark_curve,
            zero_costs=zero_costs,
        )
        if save
        else None
    )
    return run_id, result, report, benchmark_curve


def _summary_dict(run: BacktestRun) -> dict:
    return {
        "run_id": run.run_id,
        "strategy_name": run.strategy_name,
        "params": json.loads(run.params),
        "symbols_count": run.symbols_count,
        "start_date": run.start_date.isoformat(),
        "end_date": run.end_date.isoformat(),
        "period_days": run.period_days,
        "initial_cash": run.initial_cash,
        "final_equity": run.final_equity,
        "final_cash": run.final_cash,
        "total_return": run.total_return,
        "cagr": run.cagr,
        "max_drawdown": run.max_drawdown,
        "sharpe": run.sharpe,
        "risk_free_annual": run.risk_free_annual,
        "trade_count": run.trade_count,
        "win_rate": run.win_rate,
        "average_win": run.average_win,
        "average_loss": run.average_loss,
        "payoff_ratio": run.payoff_ratio,
        "total_costs": run.total_costs,
        "total_traded_value": run.total_traded_value,
        "turnover": run.turnover,
        "average_exposure": run.average_exposure,
        "rejected_orders": run.rejected_orders,
        "dropped_orders": run.dropped_orders,
        "open_positions_count": run.open_positions_count,
        "benchmark_total_return": run.benchmark_total_return,
        "benchmark_max_drawdown": run.benchmark_max_drawdown,
        "excess_return": run.excess_return,
        "zero_costs": run.zero_costs,
        "warnings": json.loads(run.warnings),
        "created_at": iso_utc(run.created_at),
    }


def list_backtests(db, limit: int = 20) -> list[dict]:
    runs = db.scalars(
        select(BacktestRun)
        .order_by(BacktestRun.created_at.desc(), BacktestRun.run_id.desc())
        .limit(limit)
    )
    return [_summary_dict(run) for run in runs]


def get_backtest(db, run_id: str) -> dict | None:
    run = db.get(BacktestRun, run_id)
    if run is None:
        return None
    trades = db.scalars(
        select(BacktestTrade)
        .where(BacktestTrade.run_id == run_id)
        .order_by(BacktestTrade.exit_date, BacktestTrade.entry_date, BacktestTrade.id)
    )
    payload = _summary_dict(run)
    payload["equity_curve"] = json.loads(run.equity_curve)
    payload["trades"] = [
        {
            "symbol": t.symbol,
            "quantity": t.quantity,
            "entry_date": t.entry_date.isoformat(),
            "exit_date": t.exit_date.isoformat(),
            "avg_cost": t.avg_cost,
            "exit_price": t.exit_price,
            "sell_costs": t.sell_costs,
            "pnl": t.pnl,
        }
        for t in trades
    ]
    return payload
