from datetime import date

import pytest

from backtest.broker import Broker
from backtest.costs import CostModel
from backtest.models import Bar, Fill, Order, Rejection, Side

D0, D1 = date(2025, 1, 1), date(2025, 1, 2)


def make_bar(volume=1_000_000, open_=1000.0, symbol="TCS", day=D1):
    return Bar(symbol, day, open_, open_ + 10, open_ - 10, open_ + 5, volume)


def order(side=Side.BUY, qty=10, symbol="TCS", placed=D0):
    return Order(symbol, side, qty, placed)


def free_broker(**kwargs):
    return Broker(cost_model=CostModel.zero(), **kwargs)


def test_buy_fills_at_next_open_plus_slippage():
    fill = free_broker().execute(order(), make_bar(), cash=1_000_000, held_quantity=0)
    assert isinstance(fill, Fill)
    assert fill.price == pytest.approx(1000.5)
    assert fill.quantity == 10
    assert fill.filled_on == D1
    assert fill.costs == 0


def test_sell_fills_below_open():
    fill = free_broker().execute(
        order(Side.SELL), make_bar(), cash=0, held_quantity=10
    )
    assert isinstance(fill, Fill)
    assert fill.price == pytest.approx(999.5)


def test_costs_are_attached_to_the_fill():
    fill = Broker().execute(order(), make_bar(), cash=1_000_000, held_quantity=0)
    assert fill.costs == pytest.approx(CostModel().total(Side.BUY, fill.gross_value))
    assert fill.costs > 0


def test_volume_cap_gives_partial_fill():
    # volume 1,000 * 10% = 100 shares allowed; order asks for 500
    fill = free_broker().execute(
        order(qty=500), make_bar(volume=1_000), cash=10_000_000, held_quantity=0
    )
    assert isinstance(fill, Fill)
    assert fill.quantity == 100


def test_volume_cap_rounding_to_zero_is_rejected():
    # volume 5 * 10% = 0.5 -> 0 shares
    result = free_broker().execute(
        order(), make_bar(volume=5), cash=1_000_000, held_quantity=0
    )
    assert isinstance(result, Rejection)
    assert "volume" in result.reason


def test_zero_volume_is_rejected():
    result = free_broker().execute(
        order(), make_bar(volume=0), cash=1_000_000, held_quantity=0
    )
    assert isinstance(result, Rejection)
    assert "volume" in result.reason


def test_buy_rejected_when_cash_is_short():
    # needs about 10,005; only 10,004 available
    result = free_broker().execute(order(), make_bar(), cash=10_004, held_quantity=0)
    assert isinstance(result, Rejection)
    assert "cash" in result.reason


def test_buy_accepted_when_cash_covers_it():
    result = free_broker().execute(order(), make_bar(), cash=10_006, held_quantity=0)
    assert isinstance(result, Fill)


def test_costs_count_towards_the_cash_check():
    # 10,005.5 covers the shares but not the roughly Rs 12 of charges
    assert isinstance(
        free_broker().execute(order(), make_bar(), cash=10_005.5, held_quantity=0),
        Fill,
    )
    result = Broker().execute(order(), make_bar(), cash=10_005.5, held_quantity=0)
    assert isinstance(result, Rejection)
    assert "cash" in result.reason


def test_sell_more_than_held_is_rejected():
    result = free_broker().execute(
        order(Side.SELL, qty=11), make_bar(), cash=0, held_quantity=10
    )
    assert isinstance(result, Rejection)
    assert "held" in result.reason


def test_sell_with_nothing_held_is_rejected():
    result = free_broker().execute(
        order(Side.SELL), make_bar(), cash=0, held_quantity=0
    )
    assert isinstance(result, Rejection)


def test_symbol_mismatch_raises():
    with pytest.raises(ValueError):
        free_broker().execute(
            order(symbol="INFY"), make_bar(symbol="TCS"), cash=1_000_000, held_quantity=0
        )


def test_cannot_fill_on_or_before_the_day_it_was_placed():
    with pytest.raises(ValueError):
        free_broker().execute(
            order(placed=D1), make_bar(day=D1), cash=1_000_000, held_quantity=0
        )
    with pytest.raises(ValueError):
        free_broker().execute(
            order(placed=D1), make_bar(day=D0), cash=1_000_000, held_quantity=0
        )


def test_invalid_settings_raise():
    with pytest.raises(ValueError):
        Broker(slippage_bps=-1)
    with pytest.raises(ValueError):
        Broker(slippage_bps=10_000)
    with pytest.raises(ValueError):
        Broker(max_volume_pct=0)
    with pytest.raises(ValueError):
        Broker(max_volume_pct=1.5)