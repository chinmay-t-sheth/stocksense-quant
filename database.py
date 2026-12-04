"""Database models, engine and migrations. SQLite and PostgreSQL are supported."""

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint, create_engine, event, text)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.sql import func

from config import BASE_DIR, settings

Base = declarative_base()


def utcnow() -> datetime:
    """Naive UTC. Every timestamp written by this application uses this."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Fundamental(Base):
    """Latest known figures for one company. One row per symbol."""

    __tablename__ = "fundamentals"
    symbol = Column(String(20), primary_key=True)
    name = Column(String(200), nullable=False)
    sector = Column(String(100))
    industry = Column(String(100))
    summary = Column(Text)
    price = Column(Float)
    market_cap = Column(Float)  # rupees crore
    pe = Column(Float)
    pb = Column(Float)
    roe = Column(Float)  # percent
    roce = Column(Float)  # percent
    revenue_growth = Column(Float)  # percent, year on year
    dividend_yield = Column(Float)  # percent
    debt_to_equity = Column(Float)  # ratio: 0.5 means debt is half of equity
    week52_high = Column(Float)
    week52_low = Column(Float)
    source = Column(String(10), nullable=False)  # "live" or "snapshot"
    fetched_at = Column(DateTime, nullable=False)
    ratios_fetched_at = Column(DateTime)
    ratios_basis = Column(String(20))  # "consolidated" or "standalone"


class RankingRun(Base):
    __tablename__ = "ranking_runs"
    run_id = Column(String(36), primary_key=True)
    run_date = Column(Date, nullable=False, index=True)
    as_of_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="running", index=True)
    algorithm_version = Column(String(20), nullable=False)
    universe_size = Column(Integer, default=0)
    result_count = Column(Integer, default=0)
    failure_count = Column(Integer, default=0)
    started_at = Column(DateTime, server_default=func.now(), nullable=False)
    completed_at = Column(DateTime, nullable=True)
    rankings = relationship("StockRanking", back_populates="run", cascade="all, delete-orphan")


class StockRanking(Base):
    __tablename__ = "stock_rankings"
    id = Column(Integer, primary_key=True)
    run_id = Column(String(36), ForeignKey("ranking_runs.run_id"), nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    rank = Column(Integer, nullable=False)
    combined_score = Column(Float)
    mag_norm = Column(Float)
    trend_norm = Column(Float)
    mag_score = Column(Float)
    mag_bias = Column(String(20))
    mag_p_abs2 = Column(Float)
    mag_p_abs3 = Column(Float)
    mag_mean_abs = Column(Float)
    trend_score = Column(Float)
    trend_direction = Column(String(10))
    avg_r2 = Column(Float)
    avg_ha_score = Column(Float)
    total_days = Column(Integer)
    up_days = Column(Integer)
    down_days = Column(Integer)
    ranked_at = Column(DateTime, server_default=func.now())
    run_date = Column(Date, index=True, nullable=False)
    run = relationship("RankingRun", back_populates="rankings")
    __table_args__ = (UniqueConstraint("run_id", "symbol", name="uq_ranking_run_symbol"),)


class JobRun(Base):
    __tablename__ = "job_runs"
    id = Column(Integer, primary_key=True)
    name = Column(String(30), nullable=False, index=True)
    status = Column(String(10), nullable=False)  # running, success, failed
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime)
    detail = Column(Text)
    __table_args__ = (
        # The database, not application code, guarantees one running job per name.
        Index("uq_job_runs_running", "name", unique=True,
              sqlite_where=text("status = 'running'"),
              postgresql_where=text("status = 'running'")),
    )

class PriceBar(Base):
    """One trading day for one company. Open, high, low and close are
    split-adjusted by Yahoo; adj_close also adjusts for dividends."""

    __tablename__ = "price_bars"
    symbol = Column(String(20), primary_key=True)
    day = Column(Date, primary_key=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    adj_close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)


class PriceSeries(Base):
    """Status of one company's stored history. Only usable series are stored."""

    __tablename__ = "price_series"
    symbol = Column(String(20), primary_key=True)
    first_day = Column(Date, nullable=False)
    last_day = Column(Date, nullable=False)
    row_count = Column(Integer, nullable=False)
    issue_counts = Column(Text, nullable=False)  # JSON, e.g. {"large_move": 1}
    fetched_at = Column(DateTime, nullable=False)

class ChatLog(Base):
    __tablename__ = "chat_log"
    id = Column(Integer, primary_key=True)
    request_id = Column(String(32), nullable=False)
    question = Column(Text, nullable=False)
    intent = Column(String(20))
    status = Column(String(20), nullable=False)
    verification = Column(String(20))
    cached = Column(Boolean, nullable=False, default=False)
    latency_ms = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)


class BacktestRun(Base):
    """Summary, parameters, and equity curve of one completed backtest run."""

    __tablename__ = "backtest_runs"
    run_id = Column(String(36), primary_key=True)
    strategy_name = Column(String(50), nullable=False, index=True)
    params = Column(Text, nullable=False)
    symbols_count = Column(Integer, nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    period_days = Column(Integer, nullable=False)
    initial_cash = Column(Float, nullable=False)
    final_equity = Column(Float, nullable=False)
    final_cash = Column(Float, nullable=False)
    total_return = Column(Float, nullable=False)
    cagr = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=False)
    sharpe = Column(Float, nullable=True)
    risk_free_annual = Column(Float, nullable=False, default=0.0)
    trade_count = Column(Integer, nullable=False)
    win_rate = Column(Float, nullable=True)
    average_win = Column(Float, nullable=True)
    average_loss = Column(Float, nullable=True)
    payoff_ratio = Column(Float, nullable=True)
    total_costs = Column(Float, nullable=False)
    total_traded_value = Column(Float, nullable=False)
    turnover = Column(Float, nullable=False)
    average_exposure = Column(Float, nullable=True)
    rejected_orders = Column(Integer, nullable=False)
    dropped_orders = Column(Integer, nullable=False)
    open_positions_count = Column(Integer, nullable=False)
    benchmark_total_return = Column(Float, nullable=True)
    benchmark_max_drawdown = Column(Float, nullable=True)
    excess_return = Column(Float, nullable=True)
    zero_costs = Column(Boolean, nullable=False, default=False)
    warnings = Column(Text, nullable=False)
    equity_curve = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)
    trades = relationship("BacktestTrade", back_populates="run", cascade="all, delete-orphan")


class BacktestTrade(Base):
    """One closed round-trip trade belonging to a BacktestRun."""

    __tablename__ = "backtest_trades"
    id = Column(Integer, primary_key=True)
    run_id = Column(
        String(36), ForeignKey("backtest_runs.run_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    symbol = Column(String(20), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    entry_date = Column(Date, nullable=False)
    exit_date = Column(Date, nullable=False)
    avg_cost = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=False)
    sell_costs = Column(Float, nullable=False)
    pnl = Column(Float, nullable=False)
    run = relationship("BacktestRun", back_populates="trades")


def make_engine(url: str):
    if url.startswith("sqlite"):
        path = url.removeprefix("sqlite:///")
        if path and path != url and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(engine, "connect")
        def _configure_sqlite(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")  # readers are not blocked by the writer
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    return create_engine(url, pool_size=5, max_overflow=10, pool_pre_ping=True,
                         connect_args={"connect_timeout": 5})


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def run_migrations() -> None:
    """Bring the schema to the latest revision. Safe to run on every start."""
    from alembic import command
    from alembic.config import Config

    config = Config(str(BASE_DIR / "alembic.ini"))
    config.attributes["embedded"] = True  # keep the application's logging setup
    command.upgrade(config, "head")


def database_ok() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
