# StockSense system design

Every component below exists to solve a stated problem. Each decision records what was rejected, what it costs and when to revisit it.

## 1. Problem and scope

People want to ask plain-language questions about Indian stocks and trust the figures in the reply.

| In scope | Out of scope |
|---|---|
| Figures and descriptions for 50 NSE companies: look up, compare, screen, summarise by sector | Advice, forecasts, live or paper trading |
| A ranking of 208 stocks by past intraday behaviour | News, filings, quarterly results, intraday/F&O/shorting backtests |
| Daily price charts | User accounts and personal data |
| Daily-bar, long-only strategy backtests on stored history (web page, CLI and API) | User-uploaded strategy code |

## 2. Constraints that shape the design

| Constraint | Consequence |
|---|---|
| The data is small and mostly numeric: 50 rows, 11 figures each | Filtering and sorting must be exact, done in code |
| Language models are unreliable at sorting and arithmetic | The model never selects or calculates figures |
| The Groq free tier observed in testing allows 8,000 tokens a minute and 1,000 requests a day | Prompts stay small, answers are cached, tables survive a rate limit |
| Yahoo Finance and Screener.in are unofficial, slow at times and sometimes wrong | Users never wait on them; data is stored, dated and cross-checked |
| No traffic figures exist for this product | One process, with a clear path to more |

## 3. Architecture

```
Browser (static HTML, CSS, JavaScript)
   │  JSON for screener, rankings, backtest, company pages      SSE for questions
   ▼
FastAPI (one process)
   ├─ read APIs ───────────────────────────────┐
   ├─ chat: plan ─► execute ─► write ─► check  │
   │         │         │          │            ▼
   │       Groq     query.py     Groq     SQLite or PostgreSQL
   │                                            ▲
   └─ worker thread: refresh (hourly), rank (after close)
                         │
               Yahoo Finance, Screener.in
```

`mcp_server.py` is an optional stdio process that reads the same database through the same query code.

| Module | Responsibility |
|---|---|
| `main.py` | HTTP routes, validation, rate limits |
| `chat.py` | One question from start to finish |
| `llm.py` | Prompts, strict schema, provider errors |
| `query.py` | The plan and its exact execution |
| `verify.py` | Figures in the text against the data |
| `store.py`, `rankings.py`, `price_store.py`, `backtest_store.py`, `database.py` | Persistence |
| `providers.py`, `market.py` | External data |
| `ranker.py` | Intraday scoring |
| `backtest/` | Deterministic daily-bar backtesting engine, costs, quality checks, metrics, strategies |
| `jobs.py`, `manage.py` | Background work, scheduling, and CLI maintenance |
| `config.py`, `security.py`, `cache.py`, `metrics.py` | Settings, admin key and headers, cache, figure definitions |
| `new.py` | Standalone research script; not used by the application |

## 4. A question, step by step

| Step | What happens | Why it is needed | If it fails |
|---|---|---|---|
| 1 | Validate: question up to 500 characters, up to 6 earlier turns | Bounds cost | 422 |
| 2 | Rate limit per client address | Protects a small shared model quota | 429 with `Retry-After` |
| 3 | Cache lookup on question, context and data version | Repeats cost nothing; new data invalidates | Continue |
| 4 | **Plan:** the model fills a strict schema (intent, companies, figures, filters, order) | Natural language to a precise query is the one thing rules did badly | Repair a near-miss, retry once with the reason, then a clear error |
| 5 | **Execute:** code selects, filters, sorts and formats | Exact and testable | A plain explanation, with no model call |
| 6 | Send the table | The user gets correct data before any prose | |
| 7 | **Write:** the model words the table | Readability | The table stays; the user is told the text failed |
| 8 | **Check:** each number in the text must exist in the data | Catches invented, converted or recalculated figures | Mismatches are named on screen |
| 9 | Cache complete answers; log the outcome | Cost and diagnosis | Logged server side |

Follow-ups send only earlier **questions** and the **symbols** shown. Answers are never sent back, so a client cannot forge what the assistant "said".

## 5. Decisions

| Decision | Problem solved | Rejected | Cost | Revisit when |
|---|---|---|---|---|
| Structured query plan | "Highest ROE" needs sorting all rows | Vector search over text chunks | Two model calls per new question | Unstructured sources such as filings are added; then retrieval is justified |
| Model names units, code converts | "5 lakh crore" was once applied as 5 crore | Asking the model to convert | One more field per filter | |
| Strict schema with real symbols as choices | The model cannot name a company that does not exist | Parsing free text | Larger prompt | The company list grows into the hundreds |
| Keyword match for business descriptions; companies matching several synonyms first | "Who makes two-wheelers?" over 50 short texts | Embeddings, which add a large model for 50 documents | Depends on the model's synonyms; lenders and suppliers can appear lower down | Many or long documents |
| Code guards on the plan | In testing the model sent a product search to a sector summary and refused an advice question outright | Relying on prompt wording | Each guard covers a known case only | A labelled question set can measure plan quality |
| Number check | Users cannot tell whether a figure was invented | A phrase-counting "confidence score" | Does not prove a figure belongs to the right company | A labelled evaluation set exists |
| Store data, refresh in the background | Screens need all companies at once; providers are slow and fail | Fetching during requests | Figures can be up to an hour old | Real-time prices are required, which needs a licensed feed |
| Check Screener pages against Yahoo's P/E | Some consolidated pages are outdated | Trusting one page | Occasional second request | A licensed data source |
| Saved snapshot as a labelled seed | A new install works at once | Empty screens | Old until the first refresh | Never needed with a persistent database |
| Rank only finished sessions; publish only with 80% coverage | A morning run scored minutes as a day; thin runs mislead | Publishing whatever downloads | Older ranking stays during outages | Exchange holiday calendar added |
| One process with a worker thread | Two periodic jobs for one instance | Celery, beat and Redis | A single instance | More than one instance |
| Database-enforced job uniqueness | A command and the server could run the same job | A lock in application memory | A crashed job blocks until its timeout | |
| In-memory cache and rate limit | Correct for one process, nothing to operate | Redis | Reset on restart | More than one instance |
| SQLite by default, PostgreSQL supported | Works with no services; scales to a server database | Requiring PostgreSQL | Both must be tested (CI does) | |
| Admin API key | Only an operator needs protected actions | Accounts and tokens that unlocked nothing for users | One shared secret | Users get personal features |
| Server-sent events | One-way streaming over HTTP | WebSockets | Proxies must not buffer | Two-way messaging |
| Plain JavaScript, own chart | Five screens; strict content policy | A framework and a chart library from a CDN | More hand-written interface code | The interface grows substantially |
| No orchestration framework | The flow is a straight line | LangGraph | None for this flow | Branching or looping agent behaviour |

## 6. Behaviour when things fail

| Failure | Behaviour |
|---|---|
| No model key | Ask page disabled with an explanation; everything else works |
| Model rate limited | Message with a countdown; if it happens while writing, the table stays |
| Model down or answer cut off | Table kept or clear error; nothing partial is cached |
| Yahoo down | Previous figures stay, dated; the refresh is marked failed and retried after 15 minutes |
| Screener down | Previous ratios stay with their own older date |
| Many downloads fail during ranking | The run stops early, publishes nothing and retries after 30 minutes |
| Server stops during a job | The job is released; after a hard crash it expires on timeout |
| Database down | `/health/ready` returns 503 |

## 7. Security

- Inputs are validated and bounded; database access goes through the ORM.
- The interface inserts all dynamic content as text. The content security policy allows only this origin.
- Admin routes need `X-Admin-Key`, compared in constant time, and are rate limited. Without a configured key they are disabled.
- The model has no tools and no private data. Its output is shown as text and its plan is validated.
- Questions are logged for diagnosis and deleted after `CHAT_LOG_RETENTION_DAYS`.
- TLS is expected from the hosting platform or a reverse proxy.

## 8. Capacity and scaling

A new question uses two model calls, an estimated 2,000 to 3,500 tokens together. On an 8,000 token a minute allowance that is only two to four new questions a minute **for all users combined**. Public use needs a higher provider tier; this is the first limit that will be reached. Cached repeats, the screener, rankings and company pages use no model quota.

Before running a second instance:
1. Move rate limits and the answer cache to Redis.
2. Run the scheduler in one dedicated process and disable it elsewhere (`SCHEDULER_ENABLED=false`).
3. Use PostgreSQL.

## 9. Known limitations

- Only 50 companies, from unofficial sources. Check each source's terms before commercial use.
- The ranking has not been backtested. It is not evidence of future behaviour.
- Exchange holidays are not modelled, so a ranking may be flagged "may be out of date" after one.
- The model can misread a question, and the same question can be planned differently after a prompt or model change. The table title and company list show what was actually looked up.
- Answer quality has been spot-checked with about fifteen live questions, not measured on a large labelled set.
- A product search can include companies that only finance or supply the product.
- The number check cannot catch a correct figure attached to the wrong company.
- Questions needing several different lookups at once are answered as one.


## 10. Backtesting engine

### Problem and scope
Researchers want to test a trading rule on past prices without risking money.

| In scope (v1) | Out of scope (v1) |
|---|---|
| Daily bars for the stored NSE companies | Intraday, F&O, shorting, leverage |
| Long-only delivery trades, whole shares | Live or paper trading |
| Strategies written by the developer as Python classes | Uploaded user code (remote code execution risk) |
| Costs, slippage, performance report, benchmark | Tax in the engine (optional report layer later) |

### Rules the engine enforces (not the strategy)
1. A strategy sees only data up to and including day t's close.
2. Orders decided on day t fill at day t+1's open, plus slippage.
3. An order that the cash cannot cover is rejected and recorded.
4. Fills are limited to a configured share of the day's volume.
5. Costs are always on. A zero-cost run must be asked for explicitly and is labelled.
6. The engine is deterministic and does no network or database access.

### Costs (NSE delivery, rates in config with an "as of" date)
STT 0.1% buy and sell; stamp duty 0.015% buy; NSE transaction charge 0.00307%; SEBI ₹10 per crore; GST 18% on brokerage, SEBI and transaction charges; brokerage and DP charge set per broker; slippage 5 bps (assumption).

### Metrics and warnings
`backtest/metrics.py` computes total return, CAGR (only when `period_days >= 365`), maximum drawdown, Sharpe ratio (risk-free rate configurable), closed trade count, win rate, average win/loss and payoff ratio (per closed trade, after costs), total costs, total traded value, turnover, average stock exposure (`1 - cash/equity`), equal-weight buy-and-hold benchmark return and drawdown, and excess return. Reports automatically attach warnings for `< 30` closed trades, `< 365` days, rejected orders, dropped last-day orders, open end-of-run positions, `< 80%` average exposure vs. the fully invested benchmark, and explicit zero-cost runs.

### Storage, CLI, API, and verification
- **History storage:** `jobs.py` (`history` job, started by hand or through the admin API, never by the scheduler) fetches daily Yahoo Finance bars from `2018-01-01`, `backtest/quality.py` drops invalid/duplicate/flat-zero-volume placeholder rows (rejecting a series if `< 60` rows or `> 2%` dropped) and warns on `> 40%` daily moves or `> 10`-day gaps, `backtest/loader.py` scales OHLC by `adj_close / close`, and `price_store.py` atomically replaces `price_bars` and `price_series`.
- **Saved runs:** `backtest_store.py` persists `BacktestRun` (summary metrics, params, warnings, equity curve JSON) and `BacktestTrade` (closed round-trip trades) in `backtest_runs` and `backtest_trades`.
- **Execution surfaces:** `manage.py backtest` (CLI) and `POST /api/backtests`, `GET /api/backtests`, `GET /api/backtests/{run_id}` (HTTP API), and the Backtest page in `frontend/`, which uses that API.
- **Independent cross-check:** `tests/backtesting/test_crosscheck.py` re-implements SMA signals, next-open fills, statutory delivery costs, proportional cash scaling, portfolio accounting, and metrics independently in plain Python + pandas and verifies numerical agreement across every daily equity point, cash point, fill, closed trade, and report metric.
- **Fair parameter split:** `scripts/param_split.py` tests 9 `(fast, slow)` pairs on `2020-01-01`–`2023-12-31` and evaluates only the training winner (`30/100`, training Sharpe `1.75`) and the `20/50` baseline on `2024-01-01`+; on stored data, `30/100` returned `15.5%` (Sharpe `0.49`) and `20/50` returned `7.7%` (Sharpe `0.26`), both behind equal-weight buy-and-hold (`43.3%`).

### Decisions
| Decision | Rejected | Cost | Revisit when |
|---|---|---|---|
| Own engine, event-loop style | vectorbt, backtrader | More code to test | Parameter sweeps become slow |
| Developer-written strategies | Uploaded code | Researchers cannot self-serve | A sandbox exists |
| Daily bars only | Intraday | Cannot test the intraday ranker | A licensed intraday source |
| Adjusted prices | Raw prices | Share counts and volume cap approximate around splits | Raw prices plus corporate-action data |

Cash shortage: when a morning's buys cost more than the cash available after sells, every buy is scaled by the same fraction (`backtest/funding.py`) and rounded down to whole shares, so the outcome does not depend on stock names or processing order. The leftover cash stays unspent. `order_priority`/`seeded_priority` remain as a diagnostic (`scripts/order_sensitivity.py`) and only change the order fills are recorded in.

### Known limitations
- **Survivorship bias:** only the 50 currently covered NSE companies are tested; delisted or failed companies are absent.
- **Unofficial data & split volume:** Yahoo Finance history can contain errors; quality checks filter obvious bad rows, and `adj_close / close` scales prices without adjusting volume, so the 10% daily volume cap is approximate around splits.
- **Idealized benchmark:** `buy_and_hold_curve` uses fractional shares and zero costs from day one, while the strategy trades whole shares, pays delivery charges, and may hold uninvested cash.
- **Scope exclusions:** no capital-gains tax modelling, no intraday/F&O/shorting/leverage, and only `sma_crossover` is implemented so far.
- **Overfitting & non-stationarity:** testing more parameters increases the chance of a lucky training winner (`scripts/param_split.py`). A backtest measures historical rules on past prices and is not evidence of future results.