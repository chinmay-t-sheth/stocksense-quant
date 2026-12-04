from datetime import date, timedelta

import pytest

from backtest.engine import BacktestResult
from backtest.metrics import build_report, format_report, trade_return, win_loss_stats
from backtest.models import ClosedTrade

START = date(2025, 1, 1)


def day(i):
    return START + timedelta(days=i)


def trade(quantity, avg_cost, pnl):
    return ClosedTrade(
        symbol="TCS", quantity=quantity, entry_date=day(0), exit_date=day(5),
        avg_cost=avg_cost, exit_price=avg_cost, sell_costs=0.0, pnl=pnl,
    )


def result_with(trades, values):
    curve = [(day(i), v) for i, v in enumerate(values)]
    return BacktestResult(
        strategy_name="t", initial_cash=values[0], start=curve[0][0], end=curve[-1][0],
        equity_curve=curve, fills=[], closed_trades=trades, rejections=[],
        open_positions={}, final_cash=values[-1], dropped_orders=[],
    )


def test_trade_return_is_result_over_amount_paid():
    assert trade_return(trade(10, 100.0, 200.0)) == pytest.approx(0.20)   # 200 / 1,000
    assert trade_return(trade(5, 200.0, -100.0)) == pytest.approx(-0.10)  # -100 / 1,000


def test_average_win_loss_and_payoff_by_hand():
    trades = [
        trade(10, 100.0, 200.0),    # +20%
        trade(10, 100.0, 100.0),    # +10%
        trade(5, 200.0, -100.0),    # -10%
        trade(10, 100.0, 0.0),      # breakeven: in neither average
    ]
    average_win, average_loss, payoff = win_loss_stats(trades)
    assert average_win == pytest.approx(0.15)
    assert average_loss == pytest.approx(-0.10)
    assert payoff == pytest.approx(1.5)


def test_no_trades_gives_nothing():
    assert win_loss_stats([]) == (None, None, None)


def test_only_wins_has_no_loss_or_payoff():
    average_win, average_loss, payoff = win_loss_stats([trade(10, 100.0, 100.0)])
    assert average_win == pytest.approx(0.10)
    assert average_loss is None and payoff is None


def test_only_losses_has_no_win_or_payoff():
    average_win, average_loss, payoff = win_loss_stats([trade(10, 100.0, -50.0)])
    assert average_win is None and payoff is None
    assert average_loss == pytest.approx(-0.05)


def test_report_includes_benchmark_drawdown():
    # Benchmark peaks at 120 then falls to 90: (120 - 90) / 120 = 25%.
    strategy = result_with([], [100, 105, 110, 115])
    benchmark = [(day(i), v) for i, v in enumerate([100, 120, 90, 110])]
    report = build_report(strategy, benchmark)
    assert report.benchmark_max_drawdown == pytest.approx(0.25)
    assert report.max_drawdown == 0


def test_report_without_benchmark_has_no_benchmark_drawdown():
    assert build_report(result_with([], [100, 101, 102])).benchmark_max_drawdown is None


def test_report_carries_win_loss_stats_and_prints_them():
    trades = [trade(10, 100.0, 200.0), trade(5, 200.0, -100.0)]
    benchmark = [(day(i), v) for i, v in enumerate([100, 110, 120])]
    report = build_report(result_with(trades, [100, 102, 104]), benchmark)
    assert report.average_win == pytest.approx(0.20)
    assert report.average_loss == pytest.approx(-0.10)
    assert report.payoff_ratio == pytest.approx(2.0)
    text = format_report(report)
    assert "Payoff ratio" in text and "Bench drawdown" in text and "Avg win / loss" in text
