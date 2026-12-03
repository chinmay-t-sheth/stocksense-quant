import json
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backtest.quality import QualityResult, check_rows
from database import Base, PriceBar, PriceSeries
from price_store import load_price_data, save_history

START = date(2025, 1, 1)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session
    engine.dispose()


def row(i, close=100.0, adj=None, **override):
    r = dict(
        date=START + timedelta(days=i), open=close, high=close * 1.01,
        low=close * 0.99, close=close,
        adj_close=close if adj is None else adj, volume=1000,
    )
    r.update(override)
    return r


def checked(symbol, n=70, close=100.0, adj=None):
    return check_rows(symbol, [row(i, close, adj) for i in range(n)])


def bar_count(db, symbol):
    return db.scalar(
        select(func.count()).select_from(PriceBar).where(PriceBar.symbol == symbol)
    )


def test_round_trip_stores_and_loads_adjusted_prices(db):
    save_history(db, checked("TCS", adj=90.0))        # adjustment factor 0.9
    data = load_price_data(db)
    assert data.symbols == ["TCS"]
    first = data.as_of(START).bars("TCS")[0]
    assert first.close == pytest.approx(90.0)
    assert first.open == pytest.approx(90.0)
    assert first.high == pytest.approx(90.9)
    assert bar_count(db, "TCS") == 70
    series = db.get(PriceSeries, "TCS")
    assert (series.first_day, series.last_day, series.row_count) == (
        START, START + timedelta(days=69), 70)
    assert json.loads(series.issue_counts) == {}


def test_saving_again_replaces_history_instead_of_appending(db):
    save_history(db, checked("TCS", n=70))
    save_history(db, checked("TCS", n=65, adj=95.0))
    assert bar_count(db, "TCS") == 65
    assert load_price_data(db).as_of(START).bars("TCS")[0].close == pytest.approx(95.0)
    assert db.get(PriceSeries, "TCS").row_count == 65


def test_unusable_series_is_refused(db):
    with pytest.raises(ValueError):
        save_history(db, checked("TCS", n=30))
    assert bar_count(db, "TCS") == 0
    assert db.get(PriceSeries, "TCS") is None


def test_failed_insert_keeps_the_previous_history(db):
    save_history(db, checked("TCS"))
    good = checked("TCS", close=200.0)
    broken = QualityResult("TCS", good.rows + [good.rows[0]], [], 71, True, None)
    with pytest.raises(IntegrityError):               # duplicate primary key
        save_history(db, broken)
    assert bar_count(db, "TCS") == 70
    assert load_price_data(db).as_of(START).bars("TCS")[0].close == pytest.approx(100.0)


def test_issue_counts_are_stored(db):
    rows = [row(i) for i in range(70)]
    rows[10] = row(10, open=100.0, high=100.0, low=100.0, volume=0)
    save_history(db, check_rows("TCS", rows))
    assert json.loads(db.get(PriceSeries, "TCS").issue_counts) == {"placeholder_row": 1}
    assert bar_count(db, "TCS") == 69


def test_loading_an_unstored_symbol_raises(db):
    save_history(db, checked("TCS"))
    with pytest.raises(ValueError, match="INFY"):
        load_price_data(db, ["TCS", "INFY"])


def test_loading_from_an_empty_database_raises(db):
    with pytest.raises(ValueError, match="manage.py history"):
        load_price_data(db)


def test_loading_a_subset(db):
    save_history(db, checked("TCS"))
    save_history(db, checked("INFY"))
    assert load_price_data(db, ["INFY"]).symbols == ["INFY"]
    assert load_price_data(db).symbols == ["INFY", "TCS"]