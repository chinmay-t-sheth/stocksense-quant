"""Reading and writing stored daily price history."""

import json
from collections import Counter

from sqlalchemy import delete, select

from backtest.data import PriceData
from backtest.loader import rows_to_bars
from backtest.quality import QualityResult
from database import PriceBar, PriceSeries, utcnow


def save_history(db, result: QualityResult) -> None:
    """Replace one company's stored history with a checked series.

    Yahoo re-scales adjusted prices whenever a dividend or split happens, so
    appending only new days would leave old and new days on different scales.
    Old rows are deleted and new ones inserted in one transaction; if anything
    fails, the previous history stays.
    """
    if not result.usable or not result.rows:
        raise ValueError(f"{result.symbol}: refusing to store an unusable series "
                         f"({result.reason})")
    rows = [
        {
            "symbol": result.symbol, "day": row["date"],
            "open": row["open"], "high": row["high"], "low": row["low"],
            "close": row["close"], "adj_close": row["adj_close"], "volume": row["volume"],
        }
        for row in result.rows
    ]
    counts = dict(sorted(Counter(issue.code for issue in result.issues).items()))
    try:
        db.execute(delete(PriceBar).where(PriceBar.symbol == result.symbol))
        db.execute(PriceBar.__table__.insert(), rows)
        series = db.get(PriceSeries, result.symbol)
        if series is None:
            series = PriceSeries(symbol=result.symbol)
            db.add(series)
        series.first_day = rows[0]["day"]
        series.last_day = rows[-1]["day"]
        series.row_count = len(rows)
        series.issue_counts = json.dumps(counts)
        series.fetched_at = utcnow()
        db.commit()
    except Exception:
        db.rollback()
        raise


def load_price_data(db, symbols: list[str] | None = None) -> PriceData:
    """Load stored history into the engine's PriceData (adjusted prices)."""
    stored = set(db.scalars(select(PriceSeries.symbol)))
    if symbols is None:
        chosen = sorted(stored)
    else:
        missing = sorted(set(symbols) - stored)
        if missing:
            raise ValueError(f"No stored price history for: {', '.join(missing)}")
        chosen = sorted(set(symbols))
    if not chosen:
        raise ValueError("No price history is stored; run: python3 manage.py history")

    bars = []
    for symbol in chosen:
        records = db.scalars(
            select(PriceBar).where(PriceBar.symbol == symbol).order_by(PriceBar.day))
        rows = [
            {"date": r.day, "open": r.open, "high": r.high, "low": r.low,
             "close": r.close, "adj_close": r.adj_close, "volume": r.volume}
            for r in records
        ]
        bars.extend(rows_to_bars(symbol, rows))
    return PriceData(bars)