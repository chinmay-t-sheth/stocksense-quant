"""Tests for saving, listing, and loading backtest runs in the database."""
from datetime import date

import pytest

import backtest_store
from database import BacktestRun, BacktestTrade


def test_execute_and_save_persists_run_and_trades(db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    seed_price_series(db, "INFY", base=200.0)

    run_id, result, report, _ = backtest_store.execute_and_save(
        db,
        strategy_name="sma_crossover",
        fast=5,
        slow=15,
        position_pct=0.25,
        initial_cash=500_000.0,
        start=date(2024, 2, 1),
    )
    assert run_id is not None
    assert report.trade_count > 0

    listing = backtest_store.list_backtests(db)
    assert len(listing) == 1
    assert listing[0]["run_id"] == run_id
    assert listing[0]["strategy_name"] == "sma_crossover"
    assert listing[0]["params"]["fast"] == 5
    assert listing[0]["symbols_count"] == 2
    assert "equity_curve" not in listing[0]

    loaded = backtest_store.get_backtest(db, run_id)
    assert loaded is not None
    assert loaded["total_return"] == pytest.approx(report.total_return)
    assert loaded["final_equity"] == pytest.approx(report.final_equity)
    assert len(loaded["equity_curve"]) == len(result.equity_curve)
    assert loaded["equity_curve"][0]["benchmark"] == pytest.approx(500_000.0)
    assert len(loaded["trades"]) == len(result.closed_trades)


def test_zero_costs_flag_is_labelled_in_saved_warnings(db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    run_id, _, report, _ = backtest_store.execute_and_save(
        db, fast=5, slow=15, zero_costs=True
    )
    loaded = backtest_store.get_backtest(db, run_id)
    assert loaded["zero_costs"] is True
    assert loaded["total_costs"] == 0.0
    assert any("Zero-cost" in w for w in loaded["warnings"])
    assert report.total_costs == 0.0


def test_no_save_skips_database_insert(db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    run_id, _, _, _ = backtest_store.execute_and_save(db, fast=5, slow=15, save=False)
    assert run_id is None
    assert backtest_store.list_backtests(db) == []


def test_deleting_run_cascades_to_trades(db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    run_id, _, _, _ = backtest_store.execute_and_save(db, fast=5, slow=15)
    assert db.query(BacktestTrade).count() > 0

    run = db.get(BacktestRun, run_id)
    db.delete(run)
    db.commit()
    assert db.query(BacktestRun).count() == 0
    assert db.query(BacktestTrade).count() == 0


def test_get_backtest_returns_none_for_unknown_id(db):
    assert backtest_store.get_backtest(db, "does-not-exist") is None
