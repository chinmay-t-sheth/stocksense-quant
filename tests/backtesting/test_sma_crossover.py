from datetime import date, timedelta

import pytest

from backtest.data import PriceData
from backtest.models import Bar, Side
from backtest.strategies.sma_crossover import SmaCrossover
from backtest.strategy import PortfolioSnapshot

START = date(2025, 1, 1)
CLOSES = [10, 10, 10, 10, 12, 14, 12, 8, 6]


def day(i):
    return START + timedelta(days=i)


def bar(symbol, i, close):
    return Bar(symbol, day(i), close, close, close, close, 1000)


def series(symbol, closes):
    return [bar(symbol, i, c) for i, c in enumerate(closes)]


def snapshot(cash=100_000.0, holdings=None, equity=100_000.0):
    return PortfolioSnapshot(cash, holdings or {}, equity)


def strategy():
    return SmaCrossover(fast=2, slow=3, position_pct=0.5)


def test_signals_appear_on_the_hand_checked_days_only():
    data = PriceData(series("TCS", CLOSES))
    held = 0
    signals = {}
    for i in range(len(CLOSES)):
        snap = snapshot(holdings={"TCS": held} if held else {})
        orders = strategy().on_close(day(i), data.as_of(day(i)), snap)
        if orders:
            signals[i] = orders
            held = orders[0].quantity if orders[0].side is Side.BUY else 0

    assert list(signals) == [4, 7]          # day 5 and day 8
    buy = signals[4][0]
    assert (buy.symbol, buy.side, buy.quantity) == ("TCS", Side.BUY, 4166)
    assert buy.placed_on == day(4)
    sell = signals[7][0]
    assert (sell.side, sell.quantity) == (Side.SELL, 4166)


def test_no_buy_when_already_holding():
    data = PriceData(series("TCS", CLOSES))
    orders = strategy().on_close(
        day(4), data.as_of(day(4)), snapshot(holdings={"TCS": 100})
    )
    assert orders == []


def test_no_sell_when_nothing_is_held():
    data = PriceData(series("TCS", CLOSES))
    assert strategy().on_close(day(7), data.as_of(day(7)), snapshot()) == []


def test_buy_is_limited_by_available_cash():
    data = PriceData(series("TCS", CLOSES))
    orders = strategy().on_close(
        day(4), data.as_of(day(4)), snapshot(cash=1_000.0)
    )
    assert orders[0].quantity == 83         # 1,000 // 12


def test_symbol_without_a_bar_today_is_skipped():
    data = PriceData(
        series("TCS", CLOSES) + series("INFY", [10, 10, 10, 12])
    )
    on_3 = strategy().on_close(day(3), data.as_of(day(3)), snapshot())
    assert [o.symbol for o in on_3] == ["INFY"]       # INFY crosses up on day 4
    on_4 = strategy().on_close(day(4), data.as_of(day(4)), snapshot())
    assert [o.symbol for o in on_4] == ["TCS"]        # INFY has no bar: skipped


def test_invalid_settings_raise():
    for kwargs in (
        dict(fast=0, slow=3), dict(fast=3, slow=3), dict(fast=5, slow=3),
        dict(fast=2, slow=3, position_pct=0),
        dict(fast=2, slow=3, position_pct=1.5),
    ):
        with pytest.raises(ValueError):
            SmaCrossover(**kwargs)