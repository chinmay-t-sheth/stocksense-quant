from datetime import date, timedelta

from backtest.quality import check_rows
from providers import fetch_yahoo_history

# 1. Look at the suspicious zero-volume days.
rows = fetch_yahoo_history("TCS", date(2025, 3, 10), date(2025, 3, 25))
for r in rows:
    print(r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"])
print()
rows = fetch_yahoo_history("TCS", date(2026, 1, 12), date(2026, 1, 20))
for r in rows:
    print(r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"])

# 2. Is 'end' exclusive? Ask for history ending today: today's row should be absent.
today = date.today()
rows = fetch_yahoo_history("TCS", today - timedelta(days=10), today)
print("\nlast date with end=today:", rows[-1]["date"], "| today is", today)

# 3. A stock with a corporate action: the biggest daily jumps in raw vs adjusted.
rows = fetch_yahoo_history("RELIANCE", date(2024, 1, 1), date(2025, 1, 1))
result = check_rows("RELIANCE", rows)
print("\nRELIANCE usable:", result.usable, "| issues:", len(result.issues))
for issue in result.issues:
    print(issue)
big = max(
    range(1, len(result.rows)),
    key=lambda i: abs(result.rows[i]["close"] / result.rows[i - 1]["close"] - 1),
)
for r in result.rows[big - 2: big + 3]:
    print(r["date"], "close", r["close"], "adj", round(r["adj_close"], 2), "vol", r["volume"])