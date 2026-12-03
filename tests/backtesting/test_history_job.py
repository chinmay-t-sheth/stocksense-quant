from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import jobs
import providers
from database import Base, PriceBar, PriceSeries

START = date(2025, 1, 1)
SYMS = ("AAA", "BBB", "CCC", "DDD", "EEE")


def make_rows(n=70, close=100.0):
    return [
        dict(date=START + timedelta(days=i), open=close, high=close * 1.01,
             low=close * 0.99, close=close, adj_close=close, volume=1000)
        for i in range(n)
    ]


@pytest.fixture()
def factory(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(jobs, "SessionLocal", session_factory)
    monkeypatch.setattr(jobs, "SYMBOLS", SYMS)
    yield session_factory
    engine.dispose()


def stored_symbols(factory):
    with factory() as db:
        return sorted(db.scalars(select(PriceSeries.symbol)))


def bar_count(factory, symbol):
    with factory() as db:
        return db.scalar(
            select(func.count()).select_from(PriceBar).where(PriceBar.symbol == symbol)
        )


def test_all_companies_stored(factory, monkeypatch):
    monkeypatch.setattr(providers, "fetch_yahoo_history",
                        lambda symbol, start, end=None: make_rows())
    detail = jobs.refresh_history()
    assert "5 of 5" in detail
    assert stored_symbols(factory) == list(SYMS)


def test_one_provider_failure_is_reported_but_the_job_succeeds(factory, monkeypatch):
    def fake(symbol, start, end=None):
        if symbol == "EEE":
            raise providers.ProviderError("down")
        return make_rows()

    monkeypatch.setattr(providers, "fetch_yahoo_history", fake)
    detail = jobs.refresh_history()
    assert "4 of 5" in detail and "EEE" in detail
    assert stored_symbols(factory) == ["AAA", "BBB", "CCC", "DDD"]


def test_too_many_failures_fail_the_job_but_keep_what_was_stored(factory, monkeypatch):
    def fake(symbol, start, end=None):
        if symbol in ("DDD", "EEE"):
            raise providers.ProviderError("down")
        return make_rows()

    monkeypatch.setattr(providers, "fetch_yahoo_history", fake)
    with pytest.raises(RuntimeError, match="3 of 5"):
        jobs.refresh_history()
    assert stored_symbols(factory) == ["AAA", "BBB", "CCC"]


def test_a_bad_download_does_not_overwrite_good_history(factory, monkeypatch):
    monkeypatch.setattr(providers, "fetch_yahoo_history",
                        lambda symbol, start, end=None: make_rows())
    jobs.refresh_history()
    assert bar_count(factory, "BBB") == 70

    def fake(symbol, start, end=None):
        return make_rows(30) if symbol == "BBB" else make_rows()

    monkeypatch.setattr(providers, "fetch_yahoo_history", fake)
    detail = jobs.refresh_history()
    assert "4 of 5" in detail and "BBB" in detail
    assert bar_count(factory, "BBB") == 70


def test_only_finished_sessions_are_requested(factory, monkeypatch):
    calls = []

    def fake(symbol, start, end=None):
        calls.append((start, end))
        return make_rows()

    monkeypatch.setattr(providers, "fetch_yahoo_history", fake)
    jobs.refresh_history()
    assert {c[0] for c in calls} == {jobs.HISTORY_START}
    assert {c[1] for c in calls} == {datetime.now(jobs.IST).date()}


def test_job_is_registered_with_a_timeout():
    assert "history" in jobs.JOBS
    assert "history" in jobs.TIMEOUTS and "history" in jobs.RETRY_AFTER_FAILURE