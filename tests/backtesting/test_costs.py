import pytest

from backtest.costs import CostModel
from backtest.models import Side

VALUE = 100_000


def test_buy_breakdown_hand_checked():
    b = CostModel().breakdown(Side.BUY, VALUE)
    assert b["brokerage"] == 0
    assert b["stt"] == pytest.approx(100.0)
    assert b["stamp_duty"] == pytest.approx(15.0)
    assert b["exchange_txn"] == pytest.approx(3.07)
    assert b["sebi"] == pytest.approx(0.10)
    assert b["ipft"] == pytest.approx(0.0001)
    # GST = 18% of (0 + 3.07 + 0.10 + 0.0001) = 0.570618
    assert b["gst"] == pytest.approx(0.570618)
    assert b["dp_charge"] == 0
    assert CostModel().total(Side.BUY, VALUE) == pytest.approx(118.740718, abs=1e-6)


def test_sell_has_dp_charge_and_no_stamp_duty():
    b = CostModel().breakdown(Side.SELL, VALUE)
    assert b["stamp_duty"] == 0
    assert b["dp_charge"] == pytest.approx(15.34)
    # 100 + 3.07 + 0.10 + 0.0001 + 0.570618 + 15.34
    assert CostModel().total(Side.SELL, VALUE) == pytest.approx(119.080718, abs=1e-6)


def test_brokerage_adds_gst():
    model = CostModel(brokerage_flat=20)
    # GST base grows by 20, so GST grows by 3.60
    assert model.breakdown(Side.BUY, VALUE)["gst"] == pytest.approx(4.170618)
    assert model.total(Side.BUY, VALUE) == pytest.approx(142.340718, abs=1e-6)


def test_zero_model_costs_nothing():
    assert CostModel.zero().total(Side.BUY, VALUE) == 0
    assert CostModel.zero().total(Side.SELL, VALUE) == 0


def test_total_equals_sum_of_breakdown():
    m = CostModel(brokerage_pct=0.0003)
    parts = m.breakdown(Side.BUY, 54_321)
    assert m.total(Side.BUY, 54_321) == pytest.approx(sum(parts.values()))


def test_rejects_non_positive_value():
    with pytest.raises(ValueError):
        CostModel().breakdown(Side.BUY, 0)