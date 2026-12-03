from datetime import date, timedelta

import pytest

from backtest.data import PriceData
from backtest.models import Bar

START = date(2025, 1, 1)


def day(i):
    return START + timedelta(days=i)


def bar(symbol, i, close=100.0):
    return Bar(symbol, day(i), close, close, close, close, 1000)


def test_input_order_does_not_matter_and_days_are_the_union():
    data = PriceData([bar("TCS", 2), bar("TCS", 0), bar("INFY", 1), bar("TCS", 1)])
    assert data.symbols == ["INFY", "TCS"]
    assert data.trading_days == [day(0), day(1), day(2)]


def test_duplicate_bar_is_rejected():
    with pytest.raises(ValueError):
        PriceData([bar("TCS", 0), bar("TCS", 0)])


def test_empty_data_is_rejected():
    with pytest.raises(ValueError):
        PriceData([])


def test_history_never_includes_the_future():
    data = PriceData([bar("TCS", i, 100 + i) for i in range(5)])
    history = data.as_of(day(2))
    assert history.closes("TCS") == [100, 101, 102]
    assert history.last_bar("TCS").date == day(2)
    assert all(b.date <= day(2) for b in history.bars("TCS"))


def test_closes_can_be_limited_to_the_last_n():
    data = PriceData([bar("TCS", i, 100 + i) for i in range(5)])
    assert data.as_of(day(4)).closes("TCS", 2) == [103, 104]
    assert data.as_of(day(1)).closes("TCS", 10) == [100, 101]


def test_before_the_first_bar_history_is_empty():
    data = PriceData([bar("TCS", 3)])
    history = data.as_of(day(0))
    assert history.closes("TCS") == []
    assert history.last_bar("TCS") is None


def test_bar_on_returns_the_exact_day_or_none():
    data = PriceData([bar("TCS", 0), bar("TCS", 2)])
    assert data.bar_on("TCS", day(2)).date == day(2)
    assert data.bar_on("TCS", day(1)) is None


def test_history_returns_copies_and_unknown_symbol_raises():
    data = PriceData([bar("TCS", i) for i in range(3)])
    history = data.as_of(day(2))
    history.closes("TCS").append(999)
    history.bars("TCS").clear()
    assert history.closes("TCS") == [100, 100, 100]
    with pytest.raises(KeyError):
        history.closes("INFY")