"""Tests for the manage.py backtest CLI command."""
import backtest_store
import manage


def test_manage_backtest_runs_and_saves(db, seed_price_series, capsys):
    seed_price_series(db, "TCS", base=100.0)
    seed_price_series(db, "INFY", base=200.0)

    exit_code = manage.main([
        "backtest",
        "--fast", "5",
        "--slow", "15",
        "--start", "2024-02-01",
        "--symbols", "tcs,infy",
    ])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Strategy        : sma_crossover" in out
    assert "Saved run:" in out
    runs = backtest_store.list_backtests(db)
    assert len(runs) == 1
    assert runs[0]["params"]["symbols"] == ["INFY", "TCS"]


def test_manage_backtest_no_save_and_error_handling(db, seed_price_series, capsys):
    assert manage.main(["backtest"]) == 1
    assert "No price history is stored" in capsys.readouterr().err

    seed_price_series(db, "TCS", base=100.0)
    exit_code = manage.main(["backtest", "--fast", "5", "--slow", "15", "--no-save"])
    assert exit_code == 0
    assert backtest_store.list_backtests(db) == []
