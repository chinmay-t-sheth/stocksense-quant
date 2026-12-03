from datetime import date

import pytest

from backtest.models import Fill, Side
from backtest.portfolio import InsufficientCash, InsufficientShares, Portfolio

D1, D2 = date(2025, 1, 1), date(2025, 1, 10)


def buy(symbol, qty, price, costs, day=D1):
    return Fill(symbol, Side.BUY, qty, price, costs, day)


def sell(symbol, qty, price, costs, day=D2):
    return Fill(symbol, Side.SELL, qty, price, costs, day)


def test_buy_then_sell_all():
    p = Portfolio(100_000)
    p.apply_fill(buy("TCS", 10, 1000, 25))
    # outlay = 10*1000 + 25 = 10,025
    assert p.cash == pytest.approx(89_975)
    assert p.quantity("TCS") == 10

    trade = p.apply_fill(sell("TCS", 10, 1100, 30))
    # proceeds = 11,000 - 30 = 10,970; pnl = 10,970 - 10,025 = 945
    assert trade.pnl == pytest.approx(945)
    assert p.cash == pytest.approx(100_945)
    assert p.quantity("TCS") == 0
    assert p.cash - p.initial_cash == pytest.approx(trade.pnl)


def test_average_cost_and_partial_sell():
    p = Portfolio(100_000)
    p.apply_fill(buy("TCS", 10, 1000, 25))   # outlay 10,025
    p.apply_fill(buy("TCS", 10, 1200, 20))   # outlay 12,020
    # avg cost = (10,025 + 12,020) / 20 = 1,102.25
    assert p.positions["TCS"].avg_cost == pytest.approx(1102.25)

    trade = p.apply_fill(sell("TCS", 5, 1300, 15))
    # proceeds = 6,500 - 15 = 6,485; basis = 5 * 1,102.25 = 5,511.25
    assert trade.pnl == pytest.approx(973.75)
    assert p.quantity("TCS") == 15
    assert p.cash == pytest.approx(84_440)

    # equity at 1,300 = 84,440 + 15*1,300 = 103,940
    assert p.equity({"TCS": 1300}) == pytest.approx(103_940)
    # realised 973.75 + unrealised 15*(1300-1102.25)=2,966.25 = 3,940
    assert p.equity({"TCS": 1300}) - p.initial_cash == pytest.approx(3_940)


def test_cannot_buy_more_than_cash():
    p = Portfolio(1_000)
    with pytest.raises(InsufficientCash):
        p.apply_fill(buy("TCS", 10, 1000, 25))
    assert p.cash == 1_000 and p.quantity("TCS") == 0


def test_cannot_sell_more_than_held():
    p = Portfolio(100_000)
    p.apply_fill(buy("TCS", 5, 1000, 10))
    with pytest.raises(InsufficientShares):
        p.apply_fill(sell("TCS", 6, 1000, 10))
    with pytest.raises(InsufficientShares):
        p.apply_fill(sell("INFY", 1, 1000, 10))


def test_equity_needs_a_price_for_every_holding():
    p = Portfolio(100_000)
    p.apply_fill(buy("TCS", 1, 1000, 0))
    with pytest.raises(KeyError):
        p.equity({})