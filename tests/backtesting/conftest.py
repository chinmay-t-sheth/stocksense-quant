"""Shared fixtures for backtesting persistence, CLI, and API tests."""
import math
from datetime import date, timedelta

import pytest

import price_store
from backtest.quality import check_rows


@pytest.fixture
def seed_price_series():
    def _seed(db, symbol: str = "TCS", base: float = 100.0, days: int = 180) -> None:
        start = date(2024, 1, 1)
        rows = []
        idx = 0
        for i in range(days + 80):
            d = start + timedelta(days=i)
            if d.weekday() >= 5:
                continue
            close = round(base * (1.0 + 0.001 * idx) * (1.0 + 0.14 * math.sin(idx / 10.0)), 2)
            rows.append({
                "date": d,
                "open": close,
                "high": round(close * 1.01, 2),
                "low": round(close * 0.99, 2),
                "close": close,
                "adj_close": close,
                "volume": 500_000.0,
            })
            idx += 1
            if idx >= days:
                break
        price_store.save_history(db, check_rows(symbol, rows))

    return _seed
