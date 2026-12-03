from datetime import date

from providers import fetch_yahoo_history


def show(symbol, start, end):
    print(f"\n{symbol}  {start} to {end} (end is exclusive)")
    for r in fetch_yahoo_history(symbol, start, end):
        print(r["date"], "O", r["open"], "H", r["high"], "L", r["low"],
              "C", r["close"], "adj", round(r["adj_close"], 2), "vol", r["volume"])


show("TCS", date(2025, 3, 14), date(2025, 3, 21))
show("ITC", date(2025, 3, 14), date(2025, 3, 21))
show("TCS", date(2026, 1, 13), date(2026, 1, 19))
show("BRITANNIA", date(2022, 9, 8), date(2022, 9, 15))
show("MANKIND", date(2024, 1, 11), date(2024, 1, 18))
show("INDUSINDBK", date(2020, 3, 23), date(2020, 3, 31))
show("RELIANCE", date(2024, 10, 24), date(2024, 11, 1))