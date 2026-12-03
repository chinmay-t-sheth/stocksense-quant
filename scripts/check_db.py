"""Read-only look at the real database. Changes nothing."""
from sqlalchemy import inspect, text

from database import engine

print("database:", engine.dialect.name, engine.url.render_as_string(hide_password=True))
insp = inspect(engine)
print("tables:", sorted(insp.get_table_names()))
print("stock_rankings indexes:", [i["name"] for i in insp.get_indexes("stock_rankings")])
for fk in insp.get_foreign_keys("stock_rankings"):
    print("foreign key:", fk["name"], fk["constrained_columns"], "->",
          fk["referred_table"], fk.get("options"))
for column in insp.get_columns("stock_rankings"):
    if column["name"] in ("symbol", "rank"):
        print(column["name"], "nullable:", column["nullable"])
with engine.connect() as conn:
    for table in ("ranking_runs", "stock_rankings", "fundamentals", "price_bars"):
        print(table, "rows:", conn.execute(text(f"select count(*) from {table}")).scalar())