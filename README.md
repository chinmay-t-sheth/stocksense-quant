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

## Screenshots

Taken on 1 January 2027. The app also has a dark mode, which follows the device setting.

**Ask:** a question in plain language, answered with its figures in a table

![Ask page listing four banks with a P/E under 15, with a table of their P/E, price and market cap](docs/screenshots/ask.png)

| Screener | Rankings |
|---|---|
| ![Screener page with 50 companies sorted by market cap](docs/screenshots/screener.png) | ![Rankings page with movement and trend scores for each stock](docs/screenshots/rankings.png) |

| Company | Backtest |
|---|---|
| ![Company page for TCS with its price chart and figures](docs/screenshots/company.png) | ![Backtest result comparing a moving-average rule with buying and holding](docs/screenshots/backtest.png) |

## Contents

- [Screenshots](#screenshots)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [How it works](#how-it-works): startup, questions, data refresh, ranking, backtest, company chart
- [Database](#database)
- [Run locally](#run-locally) and [with Docker Compose](#run-with-docker-compose)
- [Settings](#settings), [Maintenance](#maintenance), [API](#api), [MCP server](#mcp-server)
- [Tests](#tests) and [deploying](#deploying-to-hugging-face-spaces)

## Tech stack

| Layer | Technology | Used for |
|---|---|---|
| Language | Python 3.10 | Everything except the web page |
| Web server and API | FastAPI, Uvicorn, Pydantic | Routes and input validation |
| Streaming | sse-starlette (server-sent events) | Sending an answer to the browser as it is written |
| Rate limiting | SlowAPI, in memory | Limits per client address |
| Database | SQLite by default, PostgreSQL supported | All stored data |
| Database access | SQLAlchemy, Alembic | Models and schema upgrades |
| Language model | Groq, `openai/gpt-oss-20b` by default | Understanding a question and wording the answer |
| Market data | yfinance (Yahoo Finance); HTTPX and Beautiful Soup (Screener.in) | Company figures and prices |
| Calculations | pandas, NumPy | Intraday ranking |
| Backtesting | Own engine in plain Python | Daily-bar strategy tests |
| Background work | One worker thread inside the application | Refresh and ranking, with no separate queue service |
| Web page | Plain HTML, CSS and JavaScript | No framework and no build step |
| AI tool access | MCP Python SDK | Optional server for AI applications |
| Tests and delivery | pytest, GitHub Actions, Docker | CI tests on SQLite and PostgreSQL, and builds and starts the image |

## Architecture

```
Browser (frontend/)
   │  JSON: screener, rankings, backtest, company      SSE: questions
   ▼
FastAPI, one process (main.py)
   ├─ read routes ───────► store.py, rankings.py ──────┐
   ├─ questions ─────────► chat.py                     │
   │                         ├─ llm.py ──► Groq        │
   │                         ├─ query.py               ├──► SQLite or PostgreSQL
   │                         └─ verify.py              │
   ├─ backtests ─────────► backtest_store.py           │
   │                         └─ backtest/ engine ──────┤
   ├─ company chart ─────► market.py ──► Yahoo Finance │
   └─ worker thread ─────► jobs.py ────────────────────┘
                             ├─ providers.py ──► Yahoo Finance, Screener.in
                             └─ ranker.py ─────► Yahoo Finance (5-minute bars)

manage.py      command line: same jobs, same backtests, same database
mcp_server.py  optional process for AI applications: same database and query code
```

The main rule is that **the language model never selects or calculates a figure**. It turns a question into a structured plan, and later puts the result into words. Code does the filtering, sorting and arithmetic.

## Project structure

```
├── main.py                 HTTP routes, input validation, rate limits, startup
├── config.py               Settings from the environment and .env
├── security.py             Admin key check and browser security headers
├── database.py             Tables, database connection, migrations on start
│
├── chat.py                 One question from start to finish
├── llm.py                  Prompts, strict schema, language model errors
├── query.py                The query plan and its exact execution
├── verify.py               Checks figures in the answer against the data
├── metrics.py              Label, unit and source of every figure
├── cache.py                In-memory cache with expiry
│
├── universe.py             The 50 covered companies
├── providers.py            Yahoo Finance and Screener.in calls
├── store.py                Reads and writes company figures
├── stock_data_snapshot.json  Saved data shown before the first refresh
├── market.py               Prices for the company chart
├── ranker.py               Intraday ranking calculation (208 stocks)
├── rankings.py             Publishes and reads ranking runs
├── jobs.py                 Background jobs, schedule and worker thread
│
├── backtest/               Backtesting engine: no network or database access
│   ├── engine.py           The daily loop
│   ├── broker.py           Fills, slippage, volume limit, rejections
│   ├── costs.py            NSE delivery charges
│   ├── funding.py          Shares cash between buys when it is short
│   ├── portfolio.py        Cash, holdings, closed trades
│   ├── data.py             Price data that hides the future from a strategy
│   ├── loader.py           Adjusts prices for dividends
│   ├── quality.py          Price data checks
│   ├── metrics.py          Results, benchmark and warnings
│   ├── models.py           Shared data types
│   ├── strategy.py         What every strategy must provide
│   └── strategies/         sma_crossover (the only strategy so far)
├── price_store.py          Stores and loads daily price history
├── backtest_store.py       Runs, saves and lists backtests
│
├── frontend/               index.html, app.js, styles.css
├── docs/screenshots/       Pictures used in this README
├── manage.py               Command-line maintenance and backtests
├── mcp_server.py           MCP tools
├── migrations/             Alembic schema versions
├── scripts/                Backtest experiments and a demo
├── tests/                  Test suite; tests/backtesting/ covers the engine
├── Dockerfile, docker-compose.yml
└── .github/workflows/ci.yml
```

## How it works

### Startup

1. Update the database schema.
2. Load the saved snapshot for any company that has no data yet.
3. Start the worker thread. If the scheduler is on, it checks every minute for work that is due.
4. Serve the web page and the API. Without a Groq key only the Ask page is switched off.

### Asking a question

`POST /api/chat`, for example "Banks with P/E under 15":

1. **Validate** the question (up to 500 characters and 6 earlier turns) and apply the rate limit.
2. **Load** company figures and the latest ranking from the database.
3. **Cache:** return a saved answer if the same question, earlier turns and data were seen in the last 5 minutes.
4. **Plan:** the model fills in a strict form: type of question, companies, figures, filters and order. It can only choose from the real symbols and sectors.
5. **Execute:** `query.py` selects, filters, sorts and formats the rows. The table is sent to the browser immediately.
6. **Write:** the model receives only that result and describes it in a few sentences, streamed as it is written.
7. **Check:** `verify.py` looks up the figures in the text in the data and names any that are missing. It cannot tell whether a correct figure is attached to the wrong company.
8. **Save** a complete answer in the cache and record the outcome in `chat_log`.

If writing fails, the table stays on screen. Questions the data cannot answer get a plain explanation instead of a written answer.

### Refreshing company data

Runs every `DATA_REFRESH_MINUTES` (60 by default):

1. Fetch 50 companies from Yahoo Finance, four at a time.
2. Read ROCE and dividend yield from Screener.in. If the page's P/E is far from Yahoo's, the standalone page is read too and the closer one is used.
3. Save each company. If a source fails, the earlier figures stay with their own date.
4. The job is marked failed if fewer than half the companies were updated, and is retried after 15 minutes.

### Ranking stocks

Runs on first start, then after 15:45 India time once a new weekday session is expected:

1. Download 5-minute bars for 208 stocks (up to 59 days) and keep only finished sessions.
2. **Movement score:** how often, and by how much, the price moved between 9:20 and 15:15.
3. **Trend score:** how steadily the price moved during each day, using R² and Heikin-Ashi streaks.
4. Stocks are ranked against each other and both scores are scaled from 0 to 100. The final score is half movement and half trend.
5. Publish only if at least 80% of the stocks have usable data. Otherwise the earlier ranking stays.

The ranking describes the past. It has not been backtested.

### Running a backtest

First, `python3 manage.py history` downloads daily prices from 2018, drops bad rows and stores the rest. Then, for each trading day, the engine:

1. Fills yesterday's orders at today's open: sells first, then buys. Slippage and NSE charges are added, and an order is limited to 10% of the day's volume by default.
2. Scales every buy down by the same share if cash is short.
3. Values the portfolio at the close.
4. Shows the strategy data up to today only, and collects its orders for tomorrow.

The built-in strategy buys when a fast moving average crosses above a slow one and sells on the reverse. The report compares it with equal-weight buy and hold, adds warnings such as "too few trades", and is saved unless `--no-save` is used.

### Opening a company page

Figures come from the database. The price chart is the one page element that calls Yahoo Finance directly; results are cached for 15 minutes.

## Database

| Table | Contents |
|---|---|
| `fundamentals` | Latest figures and description, one row per company |
| `ranking_runs`, `stock_rankings` | Each published ranking and its rows |
| `price_bars`, `price_series` | Daily price history and its quality status |
| `backtest_runs`, `backtest_trades` | Saved backtests and their closed trades |
| `job_runs` | Background job history; also stops the same job running twice at once |
| `chat_log` | Questions and outcomes, deleted after `CHAT_LOG_RETENTION_DAYS` |

Alembic applies schema changes automatically on start.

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
