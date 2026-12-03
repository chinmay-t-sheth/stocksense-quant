from datetime import date, timedelta

import pytest

from backtest.broker import Broker
from backtest.costs import CostModel
from backtest.data import PriceData
from backtest.engine import BacktestEngine, seeded_priority
from backtest.models import Bar, Order, Side
from backtest.strategy import Strategy

START = date(2025, 1, 1)


def day(i):
    return START + timedelta(days=i)


def bar(symbol, i, open_, close, volume=1_000_000):
    return Bar(symbol, day(i), open_, max(open_, close), min(open_, close), close, volume)


def flat(symbol, days, price=100.0, volume=1_000_000):
    return [bar(symbol, i, price, price, volume) for i in days]


class Scripted(Strategy):
    """Does exactly what the script says. script = {day_index: [(side, symbol, qty)]}."""

    name = "scripted"

    def __init__(self, script):
        self.script = script

    def on_close(self, d, history, portfolio):
        i = (d - START).days
        return [Order(sym, side, qty, d) for side, sym, qty in self.script.get(i, [])]


def free_broker():
    return Broker(cost_model=CostModel.zero(), slippage_bps=0)


TCS_PRICES = PriceData([
    bar("TCS", 0, 100, 100),
    bar("TCS", 1, 110, 112),
    bar("TCS", 2, 115, 120),
    bar("TCS", 3, 130, 125),
    bar("TCS", 4, 126, 127),
])


def test_hand_checked_round_trip():
    script = {0: [(Side.BUY, "TCS", 10)], 2: [(Side.SELL, "TCS", 10)]}
    result = BacktestEngine(TCS_PRICES, Scripted(script), free_broker(), 10_000).run()

    # Day1: buy 10 at open 110 -> cash 8,900. Close 112 -> equity 8,900+1,120.
    # Day2: close 120 -> 8,900+1,200. Day3: sell 10 at open 130 -> cash 10,200.
    assert [e for _, e in result.equity_curve] == [10_000, 10_020, 10_100, 10_200, 10_200]
    assert [f.price for f in result.fills] == [110, 130]
    assert [f.filled_on for f in result.fills] == [day(1), day(3)]
    assert result.closed_trades[0].pnl == pytest.approx(200)   # 1,300 - 1,100
    assert result.final_cash == pytest.approx(10_200)
    assert result.final_equity == pytest.approx(10_200)
    assert result.open_positions == {}
    assert result.rejections == [] and result.dropped_orders == []
    assert (result.start, result.end) == (day(0), day(4))


def test_order_on_the_last_day_is_dropped_not_run():
    result = BacktestEngine(
        TCS_PRICES, Scripted({4: [(Side.BUY, "TCS", 1)]}), free_broker(), 10_000
    ).run()
    assert result.fills == []
    assert len(result.dropped_orders) == 1


def test_sells_run_before_buys_so_sale_cash_can_fund_purchases():
    data = PriceData(flat("TCS", range(4)) + flat("INFY", range(4)))
    script = {
        0: [(Side.BUY, "TCS", 10)],
        1: [(Side.BUY, "INFY", 5), (Side.SELL, "TCS", 10)],  # buy listed first
    }
    result = BacktestEngine(data, Scripted(script), free_broker(), 1_000).run()
    assert result.rejections == []
    assert result.open_positions["INFY"].quantity == 5
    assert result.final_cash == pytest.approx(500)


def test_order_with_wrong_placed_on_raises():
    class BadDate(Strategy):
        name = "bad_date"

        def on_close(self, d, history, portfolio):
            return [Order("TCS", Side.BUY, 1, START)]  # always START

    data = PriceData(flat("TCS", range(3)))
    with pytest.raises(ValueError):
        BacktestEngine(data, BadDate(), free_broker(), 10_000).run()


def test_unknown_symbol_raises():
    data = PriceData(flat("TCS", range(3)))
    with pytest.raises(ValueError):
        BacktestEngine(
            data, Scripted({0: [(Side.BUY, "XYZ", 1)]}), free_broker(), 10_000
        ).run()


def test_missing_bar_on_fill_day_is_a_rejection():
    data = PriceData(flat("TCS", range(4)) + flat("INFY", [0, 2, 3]))
    result = BacktestEngine(
        data, Scripted({0: [(Side.BUY, "INFY", 1)]}), free_broker(), 10_000
    ).run()
    assert result.fills == []
    assert len(result.rejections) == 1
    assert "no bar" in result.rejections[0].reason


def test_value_uses_last_close_when_a_held_stock_has_no_bar_today():
    data = PriceData(
        [bar("TCS", 0, 100, 100), bar("TCS", 1, 100, 100), bar("TCS", 3, 100, 130)]
        + flat("INFY", range(4))
    )
    result = BacktestEngine(
        data, Scripted({0: [(Side.BUY, "TCS", 10)]}), free_broker(), 10_000
    ).run()
    # Day 2 has no TCS bar: valued at the last close (100), not zero.
    assert [e for _, e in result.equity_curve] == [10_000, 10_000, 10_000, 10_300]


def test_start_date_still_shows_earlier_history_for_warm_up():
    class Spy(Strategy):
        name = "spy"

        def __init__(self):
            self.seen = []

        def on_close(self, d, history, portfolio):
            self.seen.append((d, len(history.closes("TCS"))))
            return []

    spy = Spy()
    data = PriceData(flat("TCS", range(5)))
    result = BacktestEngine(data, spy, free_broker(), 10_000).run(start=day(2))
    assert spy.seen == [(day(2), 3), (day(3), 4), (day(4), 5)]
    assert result.start == day(2)
    assert [d for d, _ in result.equity_curve] == [day(2), day(3), day(4)]


def test_empty_date_range_raises():
    data = PriceData(flat("TCS", range(3)))
    with pytest.raises(ValueError):
        BacktestEngine(data, Scripted({}), free_broker(), 10_000).run(start=day(100))


def test_volume_cap_gives_a_partial_fill_and_the_rest_is_dropped():
    data = PriceData(flat("TCS", range(3), volume=100))   # cap = 10 shares
    result = BacktestEngine(
        data, Scripted({0: [(Side.BUY, "TCS", 50)]}), free_broker(), 100_000
    ).run()
    assert [f.quantity for f in result.fills] == [10]
    assert result.rejections == []


def test_two_runs_give_identical_results():
    script = {0: [(Side.BUY, "TCS", 10)], 2: [(Side.SELL, "TCS", 10)]}
    engine = BacktestEngine(TCS_PRICES, Scripted(script), free_broker(), 10_000)
    assert engine.run().equity_curve == engine.run().equity_curve

def test_cash_curve_is_recorded_each_day():
    script = {0: [(Side.BUY, "TCS", 10)], 2: [(Side.SELL, "TCS", 10)]}
    result = BacktestEngine(TCS_PRICES, Scripted(script), free_broker(), 10_000).run()
    assert [c for _, c in result.cash_curve] == [10_000, 8_900, 8_900, 10_200, 10_200]

def test_default_order_funds_the_alphabetically_first_stock_when_cash_is_short():
    data = PriceData(flat("AAA", range(3)) + flat("BBB", range(3)))
    script = {0: [(Side.BUY, "BBB", 10), (Side.BUY, "AAA", 10)]}   # 1,000 each; cash for one
    result = BacktestEngine(data, Scripted(script), free_broker(), 1_000).run()
    assert [f.symbol for f in result.fills] == ["AAA"]
    assert [r.order.symbol for r in result.rejections] == ["BBB"]


def test_a_custom_priority_changes_who_gets_the_cash():
    data = PriceData(flat("AAA", range(3)) + flat("BBB", range(3)))
    script = {0: [(Side.BUY, "AAA", 10), (Side.BUY, "BBB", 10)]}
    result = BacktestEngine(
        data, Scripted(script), free_broker(), 1_000,
        order_priority=lambda o: -ord(o.symbol[0]),
    ).run()
    assert [f.symbol for f in result.fills] == ["BBB"]
    assert [r.order.symbol for r in result.rejections] == ["AAA"]


def test_seeded_priority_is_repeatable():
    data = PriceData(flat("AAA", range(3)) + flat("BBB", range(3)) + flat("CCC", range(3)))
    script = {0: [(Side.BUY, s, 10) for s in ("AAA", "BBB", "CCC")]}
    runs = [
        BacktestEngine(data, Scripted(script), free_broker(), 1_000,
                       order_priority=seeded_priority(7)).run()
        for _ in range(2)
    ]
    assert [f.symbol for f in runs[0].fills] == [f.symbol for f in runs[1].fills]
    assert len(runs[0].fills) == 1