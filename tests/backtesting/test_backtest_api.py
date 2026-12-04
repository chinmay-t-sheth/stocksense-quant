"""API tests for running and fetching backtests."""


def test_backtest_api_requires_price_history(client):
    response = client.post("/api/backtests", json={"fast": 5, "slow": 15})
    assert response.status_code == 503
    assert client.get("/api/backtests").json() == {"backtests": []}
    assert client.get("/api/backtests/missing-id").status_code == 404


def test_backtest_api_run_list_and_fetch(client, db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    seed_price_series(db, "INFY", base=200.0)

    created = client.post("/api/backtests", json={
        "strategy": "sma_crossover",
        "fast": 5,
        "slow": 15,
        "position_pct": 0.25,
        "initial_cash": 500_000.0,
        "start": "2024-02-01",
        "symbols": ["tcs", "infy"],
    })
    assert created.status_code == 201
    run = created.json()["backtest"]
    run_id = run["run_id"]
    assert run["strategy_name"] == "sma_crossover"
    assert run["symbols_count"] == 2
    assert len(run["equity_curve"]) > 100
    assert run["trade_count"] > 0 and len(run["trades"]) == run["trade_count"]

    listing = client.get("/api/backtests").json()["backtests"]
    assert len(listing) == 1
    assert listing[0]["run_id"] == run_id
    assert "equity_curve" not in listing[0]

    fetched = client.get(f"/api/backtests/{run_id}")
    assert fetched.status_code == 200
    assert fetched.json()["backtest"]["run_id"] == run_id


def test_backtest_api_validation_errors(client, db, seed_price_series):
    seed_price_series(db, "TCS", base=100.0)
    for payload in (
        {"fast": 50, "slow": 20},
        {"symbols": ["NOT_A_STOCK"]},
        {"symbols": []},
        {"start": "2025-01-01", "end": "2024-01-01"},
        {"initial_cash": 10},
    ):
        assert client.post("/api/backtests", json=payload).status_code == 422

    empty_range = client.post("/api/backtests", json={"start": "2030-01-01"})
    assert empty_range.status_code == 400
