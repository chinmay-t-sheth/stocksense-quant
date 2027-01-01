---
title: StockSense AI
emoji: 📈
colorFrom: blue
colorTo: green
sdk: docker
pinned: false
---

# StockSense

Research 50 NSE-listed companies in plain language, screen and compare their figures, and see a ranking of past intraday behaviour. It is a research tool, not advice and not a trading system.

Design and the reason for every component: [DESIGN.md](DESIGN.md).

## What it does

| Page | What you get | Needs a Groq key |
|---|---|---|
| Ask | Questions such as "Banks with P/E under 15" or "Compare TCS and Infosys". Every answer shows its data table, dates, and a check that quoted figures exist in the data | Yes |
| Screener | Sort and filter all companies | No |
| Rankings | Intraday movement and trend scores for 208 stocks | No |
| Backtest | Run a moving-average crossover rule on stored daily prices, with trading costs, against equal-weight buy and hold. Recent runs are saved. Needs price history first (see [Maintenance](#maintenance)) | No |
| Company | Figures with source and date, price chart, business description | No |

## Run locally

Python 3.10.

```bash
python3.10 -m venv venv
```

```bash
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Add `GROQ_API_KEY` to `.env`, with no space after `=`. Then:

```bash
python3 main.py
```

Open http://localhost:7860. The database is created and updated automatically. A saved data snapshot is shown, clearly labelled, until the first live refresh succeeds (usually under a minute). The first ranking takes several minutes.

## Run with Docker Compose

```bash
docker compose up --build
```

This starts the application and PostgreSQL.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | empty | Enables the Ask page |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Must support strict JSON schema output |
| `DATABASE_URL` | `sqlite:///data/stocksense.db` | SQLite or PostgreSQL |
| `ADMIN_API_KEY` | empty (admin off) | At least 24 characters |
| `SCHEDULER_ENABLED` | `true` | Background refresh and ranking |
| `DATA_REFRESH_MINUTES` | `60` | Minimum 15 |
| `CHAT_RATE_LIMIT` | `20/minute` | Per client address |
| `CHAT_LOG_RETENTION_DAYS` | `30` | Older question logs are deleted |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Trusted reverse proxies. Behind an untrusted proxy all users share one rate limit |
| `PORT` | `7860` | |

## Maintenance

```bash
python3 manage.py migrate
```

```bash
python3 manage.py refresh
```

```bash
python3 manage.py rank
```

```bash
python3 manage.py history
```

Every backtest, including one from the Backtest page, needs stored price history, so run `history` once first. The scheduler does not download it, so run `history` again whenever you want newer prices.

```bash
python3 manage.py backtest --start 2020-01-01
```

Backtest runs are saved to the database by default (pass `--no-save` to skip saving). Options include `--strategy`, `--fast`, `--slow`, `--position-pct`, `--cash`, `--start`, `--end`, `--symbols`, `--slippage-bps`, `--max-volume-pct`, `--risk-free`, and `--zero-costs`.

## API

| Method and path | Purpose |
|---|---|
| `GET /health/live`, `GET /health/ready` | Health checks |
| `GET /api/status` | Data freshness and running jobs |
| `GET /api/companies` | All companies |
| `GET /api/companies/{symbol}` | One company |
| `GET /api/companies/{symbol}/history?period=3mo` | `1mo`, `3mo`, `6mo`, `1y` |
| `GET /api/rankings?limit=250` | Latest published ranking |
| `POST /api/chat` | Question; replies with server-sent events `status`, `data`, `token`, `done` or `error` |
| `POST /api/backtests` | Run a strategy on stored daily price bars and save the run (`201`) |
| `GET /api/backtests?limit=20` | List recent saved backtest runs |
| `GET /api/backtests/{run_id}` | Fetch one saved backtest run with equity curve and closed trades |
| `POST /api/admin/jobs/{refresh\|rank\|history}` | Queue a job |
| `GET /api/admin/jobs` | Recent jobs |
| `GET /api/admin/analytics` | Question outcomes and latency |

Admin routes need the header `X-Admin-Key`. Interactive documentation is at `/docs`.

```json
{"question": "What about its P/E?",
 "history": [{"question": "Tell me about TCS", "symbols": ["TCS"]}]}
```

## MCP server

Tools: `list_supported_stocks`, `get_stock_info`, `screen_stocks`, `get_intraday_ranking`.

```json
{"mcpServers": {"stocksense": {
  "command": "/path/to/stocksense/venv/bin/python",
  "args": ["/path/to/stocksense/mcp_server.py"]}}}
```

## Standalone script

`new.py` is a separate research script that ranks stocks by average daily range, wicks and Heikin-Ashi streaks for one target date. The application does not use it, and it is left out of the Docker image.

## Tests

```bash
pip install -r requirements-dev.txt
```

```bash
pytest -q
```

Tests use a temporary database and no external services. Set `TEST_DATABASE_URL` to run them against PostgreSQL. **The tests delete all rows in that database**, so never point it at real data.

## Deploying to Hugging Face Spaces

Add `GROQ_API_KEY` as a Space secret. Without persistent storage the SQLite database is rebuilt after each restart: the snapshot shows first, then live data and the ranking are fetched again.

## Upgrading from version 2

- API paths moved under `/api`, and `/query`, `/query/stream`, `/stocks`, `/auth/*`, `/cache`, `/index` were removed.
- User accounts were replaced by `ADMIN_API_KEY`. `SECRET_KEY` and `REDIS_URL` are no longer read.
- Redis, Celery, ChromaDB and the embedding models are no longer used. A local `chroma_db/` folder can be deleted.
- The database upgrade only adds tables. `users`, `query_log` and `stock_cache` are left untouched; delete them yourself if you no longer want that data.
- Ranking algorithm version 2.2 ignores unfinished sessions, so scores differ from 2.1.
