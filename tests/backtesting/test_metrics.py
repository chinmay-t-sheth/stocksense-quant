import math
from datetime import date, timedelta

import pytest

from backtest.data import PriceData
from backtest.engine import BacktestResult
from backtest.metrics import (
    build_report, buy_and_hold_curve, cagr, daily_returns,
    format_report, max_drawdown, sharpe_ratio, total_return,
)
from backtest.models import Bar, ClosedTrade, Fill, Order, Rejection, Side
from backtest.portfolio import Position
from dataclasses import replace

START = date(2025, 1, 1)


def day(i):
    return START + timedelta(days=i)


def bar(symbol, i, close):
    return Bar(symbol, day(i), close, close, close, close, 1000)


def trade(pnl):
    return ClosedTrade("TCS", 10, day(0), day(1), 100.0, 101.0, 1.0, pnl)


def make_result(curve, fills=None, trades=None, rejections=None,
                open_positions=None, dropped=None):
    return BacktestResult(
        strategy_name="test",
        initial_cash=curve[0][1],
        start=curve[0][0],
        end=curve[-1][0],
        equity_curve=curve,
        fills=fills or [],
        closed_trades=trades or [],
        rejections=rejections or [],
        open_positions=open_positions or {},
        final_cash=curve[-1][1],
        dropped_orders=dropped or [],
    )


def curve_of(values):
    return [(day(i), v) for i, v in enumerate(values)]


# ---------- pure functions ----------

def test_total_return_hand_checked():
    assert total_return([100, 110, 121]) == pytest.approx(0.21)


def test_cagr_hand_checked():
    # 100 -> 121 over 730 days (2 years): 1.21 ** (365.25/730) - 1, about 10%
    assert cagr(100, 121, date(2025, 1, 1), date(2027, 1, 1)) == pytest.approx(
        0.10, abs=1e-4
    )


def test_cagr_is_none_for_zero_days():
    assert cagr(100, 121, date(2025, 1, 1), date(2025, 1, 1)) is None


def test_max_drawdown_hand_checked():
    # peak 120, lowest point after it 80: (120 - 80) / 120 = 1/3
    assert max_drawdown([100, 120, 90, 110, 80, 100]) == pytest.approx(1 / 3)


def test_max_drawdown_is_zero_when_only_rising():
    assert max_drawdown([100, 101, 105]) == 0


def test_daily_returns():
    assert daily_returns([100, 110, 99]) == pytest.approx([0.10, -0.10])


def test_sharpe_hand_checked():
    # mean 0.01; sample stdev = sqrt(0.0004/3); mean/stdev = sqrt(3)/2;
    # times sqrt(4) = sqrt(3)
    assert sharpe_ratio([0.02, 0.0, 0.02, 0.0], 0.0, 4) == pytest.approx(math.sqrt(3))


def test_sharpe_subtracts_risk_free_rate():
    # 4% a year over 4 periods = 1% per period, which equals the mean return
    assert sharpe_ratio([0.02, 0.0, 0.02, 0.0], 0.04, 4) == pytest.approx(0, abs=1e-9)


def test_sharpe_is_none_without_variation_or_data():
    assert sharpe_ratio([0.01, 0.01, 0.01]) is None
    assert sharpe_ratio([0.01]) is None


# ---------- benchmark ----------

def test_benchmark_equal_weight_hand_checked():
    data = PriceData(
        [bar("A", 0, 100), bar("A", 1, 110), bar("A", 2, 120)]
        + [bar("B", 0, 50), bar("B", 1, 50), bar("B", 2, 40)]
    )
    # 1,000 split 500/500: A = 5 shares, B = 10 shares
    # day0 500+500, day1 550+500, day2 600+400
    curve = buy_and_hold_curve(data, [day(0), day(1), day(2)], 1000)
    assert [v for _, v in curve] == pytest.approx([1000, 1050, 1000])


def test_benchmark_ignores_stocks_not_yet_listed():
    data = PriceData(
        [bar("A", 0, 100), bar("A", 1, 110), bar("A", 2, 120)]
        + [bar("C", 1, 10), bar("C", 2, 10)]
    )
    curve = buy_and_hold_curve(data, [day(0), day(1), day(2)], 1000)
    assert [v for _, v in curve] == pytest.approx([1000, 1100, 1200])


def test_benchmark_needs_at_least_one_stock():
    data = PriceData([bar("A", 5, 100)])
    with pytest.raises(ValueError):
        buy_and_hold_curve(data, [day(0)], 1000)


# ---------- report ----------

def test_report_hand_checked_numbers():
    fills = [
        Fill("TCS", Side.BUY, 10, 100.0, 5.0, day(1)),     # gross 1,000
        Fill("TCS", Side.SELL, 10, 110.0, 6.0, day(3)),    # gross 1,100
    ]
    result = make_result(
        curve_of([1000, 1100, 990, 1210, 1100]),
        fills=fills,
        trades=[trade(50), trade(-20), trade(10)],
    )
    benchmark = curve_of([1000, 1000, 1000, 1000, 1050])
    r = build_report(result, benchmark_curve=benchmark)

    assert r.total_return == pytest.approx(0.10)
    assert r.max_drawdown == pytest.approx(0.10)       # (1100 - 990) / 1100
    assert r.trade_count == 3
    assert r.win_rate == pytest.approx(2 / 3)
    assert r.total_costs == pytest.approx(11)
    assert r.total_traded_value == pytest.approx(2100)
    assert r.turnover == pytest.approx(2100 / 1080)    # mean equity = 5400 / 5
    assert r.benchmark_total_return == pytest.approx(0.05)
    assert r.excess_return == pytest.approx(0.05)
    assert r.period_days == 4
    assert r.cagr is None                              # under one year
    assert r.sharpe is not None


def test_report_warns_about_weak_sample_short_period_and_rejections():
    rejection = Rejection(Order("TCS", Side.BUY, 1, day(0)), "insufficient cash", day(1))
    result = make_result(
        curve_of([1000, 1100, 990]),
        trades=[trade(50), trade(-20), trade(10)],
        rejections=[rejection],
    )
    warnings = build_report(result).warnings
    assert any("Only 3 closed trades" in w for w in warnings)
    assert any("under one year" in w for w in warnings)
    assert any("rejected" in w for w in warnings)


def test_report_shows_cagr_for_a_long_period():
    result = make_result([(date(2025, 1, 1), 100.0), (date(2027, 1, 1), 121.0)])
    r = build_report(result)
    assert r.period_days == 730
    assert r.cagr == pytest.approx(0.10, abs=1e-4)
    assert not any("under one year" in w for w in r.warnings)


def test_report_notes_open_positions_and_dropped_orders():
    result = make_result(
        curve_of([1000, 1010]),
        open_positions={"TCS": Position(5, 100.0, day(0))},
        dropped=[Order("TCS", Side.BUY, 1, day(1))],
    )
    warnings = build_report(result).warnings
    assert any("still open" in w for w in warnings)
    assert any("never ran" in w for w in warnings)


def test_report_needs_two_days():
    with pytest.raises(ValueError):
        build_report(make_result(curve_of([1000])))


def test_format_report_mentions_key_figures():
    text = format_report(build_report(make_result(curve_of([1000, 1100, 990]))))
    for label in ("Total return", "Max drawdown", "Sharpe", "Win rate", "Benchmark"):
        assert label in text

def test_average_exposure_hand_checked():
    # equity flat at 1,000; cash 1000, 500, 500, 0 -> exposure 0, .5, .5, 1 -> mean .5
    result = replace(
        make_result(curve_of([1000, 1000, 1000, 1000])),
        cash_curve=curve_of([1000, 500, 500, 0]),
    )
    assert build_report(result).average_exposure == pytest.approx(0.5)


def test_low_exposure_warns_when_a_benchmark_is_given():
    result = replace(
        make_result(curve_of([1000, 1000, 1000, 1000])),
        cash_curve=curve_of([1000, 500, 500, 0]),
    )
    benchmark = curve_of([1000, 1010, 1020, 1030])
    assert any("held cash" in w for w in build_report(result, benchmark).warnings)
    assert not any("held cash" in w for w in build_report(result).warnings)


def test_exposure_is_none_without_a_cash_curve():
    assert build_report(make_result(curve_of([1000, 1100]))).average_exposure is None