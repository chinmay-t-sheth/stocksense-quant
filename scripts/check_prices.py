# scripts/check_prices.py
from sqlalchemy import text
from database import engine

with engine.connect() as conn:
    rows = conn.execute(text(
        "select symbol, first_day, last_day, row_count, issue_counts "
        "from price_series order by symbol"
    )).all()
for row in rows:
    print(row)