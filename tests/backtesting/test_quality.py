import math
from datetime import date, timedelta

from backtest.quality import check_rows

START = date(2025, 1, 1)


def row(i, close=100.0, **override):
    r = dict(
        date=START + timedelta(days=i), open=close, high=close * 1.01,
        low=close * 0.99, close=close, adj_close=close, volume=1000,
    )
    r.update(override)
    return r


def rows(n=70):
    return [row(i) for i in range(n)]


def codes(result):
    return [issue.code for issue in result.issues]


def test_clean_data_has_no_issues():
    result = check_rows("TCS", rows())
    assert result.issues == [] and result.usable and result.reason is None
    assert len(result.rows) == 70 and result.input_count == 70


def test_non_positive_price_row_is_dropped():
    data = rows()
    data[10] = row(10, close=0.0)
    result = check_rows("TCS", data)
    assert len(result.rows) == 69
    assert codes(result) == ["invalid_price"]
    assert result.issues[0].severity == "error"
    assert result.issues[0].day == START + timedelta(days=10)
    assert result.usable


def test_nan_price_row_is_dropped():
    data = rows()
    data[10] = row(10, close=float("nan"))
    result = check_rows("TCS", data)
    assert len(result.rows) == 69 and codes(result) == ["invalid_price"]


def test_high_below_low_is_dropped():
    data = rows()
    data[10] = row(10, high=98.0, low=99.0)
    result = check_rows("TCS", data)
    assert codes(result) == ["high_below_low"] and len(result.rows) == 69


def test_duplicate_date_keeps_the_last():
    data = rows() + [row(5, close=101.0)]
    result = check_rows("TCS", data)
    assert codes(result) == ["duplicate_date"]
    assert len(result.rows) == 70 and result.input_count == 71
    kept = [r for r in result.rows if r["date"] == START + timedelta(days=5)]
    assert len(kept) == 1 and kept[0]["close"] == 101.0


def test_unsorted_input_comes_back_sorted():
    result = check_rows("TCS", list(reversed(rows())))
    dates = [r["date"] for r in result.rows]
    assert dates == sorted(dates) and result.issues == []


def test_close_outside_the_day_range_is_a_warning_and_row_is_kept():
    data = rows()
    data[10] = row(10, close=105.0, open=100.0, high=101.0, low=99.0)
    result = check_rows("TCS", data)
    assert codes(result) == ["price_outside_range"]
    assert result.issues[0].severity == "warning"
    assert len(result.rows) == 70


def test_large_one_day_move_is_a_warning():
    data = [row(i, close=100.0 if i < 30 else 50.0) for i in range(70)]
    result = check_rows("TCS", data)
    assert codes(result) == ["large_move"]
    assert result.issues[0].day == START + timedelta(days=30)
    assert result.usable and len(result.rows) == 70


def test_long_gap_is_a_warning():
    data = [row(i) for i in range(35)] + [row(i) for i in range(47, 82)]
    result = check_rows("TCS", data)
    assert codes(result) == ["gap"]
    assert result.issues[0].day == START + timedelta(days=47)


def test_flat_zero_volume_row_is_dropped_as_a_placeholder():
    data = rows()
    data[10] = row(10, open=100.0, high=100.0, low=100.0, volume=0)  # close is 100
    result = check_rows("TCS", data)
    assert codes(result) == ["placeholder_row"]
    assert result.issues[0].severity == "error"
    assert len(result.rows) == 69


def test_zero_volume_with_a_moving_price_is_kept_with_a_warning():
    data = rows()
    data[10] = row(10, volume=0)       # the helper row has a real high-low range
    result = check_rows("TCS", data)
    assert codes(result) == ["zero_volume"]
    assert result.issues[0].severity == "warning"
    assert len(result.rows) == 70


def test_too_few_rows_is_unusable():
    result = check_rows("TCS", rows(30))
    assert not result.usable and "usable rows" in result.reason


def test_too_many_invalid_rows_is_unusable():
    data = rows()
    for i in (10, 20, 30):
        data[i] = row(i, close=float("nan"))
    result = check_rows("TCS", data)
    assert not result.usable and "invalid" in result.reason
    assert len(result.rows) == 67