"""Maintenance commands: migrate the database, run a background job, or run a backtest."""

import argparse
import logging
import sys
from collections import Counter
from datetime import date

import backtest_store
from backtest.metrics import format_report
from backtest.strategies import STRATEGIES
from database import SessionLocal, run_migrations
from jobs import JOBS, run_job
from store import seed_from_snapshot


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    return date.fromisoformat(value)


def _parse_symbols(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    items = [s.strip().upper() for s in raw.split(",") if s.strip()]
    return items or None


def _run_backtest(args: argparse.Namespace) -> int:
    try:
        start = _parse_date(args.start)
        end = _parse_date(args.end)
    except ValueError as exc:
        print(f"Invalid date: {exc}", file=sys.stderr)
        return 1

    try:
        with SessionLocal() as db:
            run_id, result, report, _ = backtest_store.execute_and_save(
                db,
                strategy_name=args.strategy,
                fast=args.fast,
                slow=args.slow,
                position_pct=args.position_pct,
                initial_cash=args.cash,
                start=start,
                end=end,
                symbols=_parse_symbols(args.symbols),
                slippage_bps=args.slippage_bps,
                max_volume_pct=args.max_volume_pct,
                zero_costs=args.zero_costs,
                risk_free_annual=args.risk_free,
                save=not args.no_save,
            )
    except ValueError as exc:
        print(f"backtest failed: {exc}", file=sys.stderr)
        return 1

    print(format_report(report))
    if args.zero_costs:
        print("Note: zero-cost run (brokerage, taxes, and charges turned off).")
    reasons = Counter(r.reason.split(":")[0] for r in result.rejections)
    print("Rejected orders by reason:", dict(reasons) if reasons else "none")
    print(f"Orders filled: {len(result.fills)} | open positions at the end: {len(result.open_positions)}")
    if run_id is not None:
        print(f"Saved run: {run_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="StockSense maintenance")
    parser.add_argument(
        "command",
        choices=["migrate", *JOBS, "backtest"],
        help="migrate: update the schema; refresh: fetch company data; "
             "rank: publish the intraday ranking; history: fetch daily price bars; "
             "backtest: run a strategy on stored price history",
    )
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default="sma_crossover")
    parser.add_argument("--start", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", help="End date (YYYY-MM-DD)")
    parser.add_argument("--cash", type=float, default=1_000_000.0)
    parser.add_argument("--fast", type=int, default=20)
    parser.add_argument("--slow", type=int, default=50)
    parser.add_argument("--position-pct", type=float, default=0.10)
    parser.add_argument("--symbols", help="Comma-separated NSE symbols (default: all stored)")
    parser.add_argument("--slippage-bps", type=float, default=5.0)
    parser.add_argument("--max-volume-pct", type=float, default=0.10)
    parser.add_argument("--risk-free", type=float, default=0.0)
    parser.add_argument("--zero-costs", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    run_migrations()
    with SessionLocal() as db:
        seed_from_snapshot(db)
    if args.command == "migrate":
        print("Database is up to date.")
        return 0
    if args.command == "backtest":
        return _run_backtest(args)
    outcome = run_job(args.command)
    print(f"{args.command}: {outcome}")
    return 0 if outcome == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
