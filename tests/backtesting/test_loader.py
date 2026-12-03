from datetime import date

import pytest

from backtest.loader import rows_to_bars


def raw(adj_close=90.0):
    return dict(
        date=date(2025, 1, 1), open=100.0, high=102.0, low=99.0,
        close=100.0, adj_close=adj_close, volume=500,
    )


def test_prices_are_scaled_by_the_adjustment_factor():
    bar = rows_to_bars("TCS", [raw(90.0)])[0]     # factor 0.9
    assert (bar.open, bar.high, bar.low, bar.close) == pytest.approx(
        (90.0, 91.8, 89.1, 90.0)
    )
    assert bar.volume == 500 and bar.symbol == "TCS"


def test_no_adjustment_leaves_prices_unchanged():
    bar = rows_to_bars("TCS", [raw(100.0)])[0]
    assert (bar.open, bar.close) == pytest.approx((100.0, 100.0))


def test_empty_rows_give_no_bars():
    assert rows_to_bars("TCS", []) == []