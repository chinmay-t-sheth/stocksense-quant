from datetime import date

import pandas as pd
import pytest

from providers import ProviderError, normalize_history


def make_frame():
    index = pd.DatetimeIndex(["2025-01-01", "2025-01-02"], tz="Asia/Kolkata")
    return pd.DataFrame(
        {
            "Open": [100.0, 101.0], "High": [102.0, 103.0], "Low": [99.0, 100.0],
            "Close": [101.0, 102.0], "Adj Close": [100.5, 101.5],
            "Volume": [1000, 2000],
        },
        index=index,
    )


def test_rows_are_plain_numbers_and_dates():
    rows = normalize_history("TCS", make_frame())
    assert rows[0] == {
        "date": date(2025, 1, 1), "open": 100.0, "high": 102.0, "low": 99.0,
        "close": 101.0, "adj_close": 100.5, "volume": 1000.0,
    }
    assert rows[1]["date"] == date(2025, 1, 2)


def test_unreadable_numbers_become_none():
    frame = make_frame()
    frame.loc[frame.index[0], "Close"] = float("nan")
    assert normalize_history("TCS", frame)[0]["close"] is None


def test_empty_history_raises():
    with pytest.raises(ProviderError):
        normalize_history("TCS", pd.DataFrame())


def test_missing_adjusted_close_raises():
    with pytest.raises(ProviderError):
        normalize_history("TCS", make_frame().drop(columns=["Adj Close"]))