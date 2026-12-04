"""Quality checks for daily price rows. Pure functions: no network, no database.

A row is a dict with keys: date, open, high, low, close, adj_close, volume.
Unusable rows are dropped and recorded; suspicious rows are kept and recorded.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

MAX_DAILY_MOVE = 0.40        # a one-day close-to-close move above 40% is suspect
MAX_GAP_DAYS = 10            # calendar days between consecutive bars
RANGE_TOLERANCE = 0.005      # open/close may sit 0.5% outside the high-low range
MAX_DROPPED_SHARE = 0.02     # reject a series if more than 2% of rows were dropped
MIN_ROWS = 60                # reject a series shorter than this


@dataclass(frozen=True)
class Issue:
    symbol: str
    day: date | None
    code: str
    detail: str
    severity: str            # "error": row dropped; "warning": row kept


@dataclass
class QualityResult:
    symbol: str
    rows: list[dict]         # clean rows, sorted by date
    issues: list[Issue]
    input_count: int
    usable: bool
    reason: str | None       # why the series is not usable


def _positive(x) -> bool:
    return (
        isinstance(x, (int, float)) and not isinstance(x, bool)
        and math.isfinite(x) and x > 0
    )


def _row_problem(row: dict) -> tuple[str, str] | None:
    if not isinstance(row.get("date"), date):
        return "invalid_date", "date is missing or not a date"
    for name in ("open", "high", "low", "close", "adj_close"):
        if not _positive(row.get(name)):
            return "invalid_price", f"{name} is missing, not finite or not positive"
    volume = row.get("volume")
    if not (
        isinstance(volume, (int, float)) and not isinstance(volume, bool)
        and math.isfinite(volume) and volume >= 0
    ):
        return "invalid_volume", "volume is missing, not finite or negative"

    if volume == 0 and row["open"] == row["high"] == row["low"] == row["close"]:
        return "placeholder_row", (
            "zero volume and a flat price (open = high = low = close): "
            "no real trading data for this day"
        )
    if row["high"] < row["low"]:
        return "high_below_low", f"high {row['high']} is below low {row['low']}"
    return None


def check_rows(symbol: str, rows: list[dict]) -> QualityResult:
    issues: list[Issue] = []
    input_count = len(rows)
    ordered = sorted(rows, key=lambda r: r["date"])

    valid = []
    for row in ordered:
        problem = _row_problem(row)
        if problem:
            issues.append(Issue(symbol, row.get("date"), problem[0], problem[1], "error"))
        else:
            valid.append(row)

    clean: list[dict] = []
    for row in valid:
        if clean and clean[-1]["date"] == row["date"]:
            issues.append(Issue(
                symbol, row["date"], "duplicate_date",
                "more than one row for this date; kept the last", "error",
            ))
            clean[-1] = row
        else:
            clean.append(row)

    previous = None
    for row in clean:
        low, high = row["low"], row["high"]
        for field in ("open", "close"):
            value = row[field]
            if value < low * (1 - RANGE_TOLERANCE) or value > high * (1 + RANGE_TOLERANCE):
                issues.append(Issue(
                    symbol, row["date"], "price_outside_range",
                    f"{field} {value:.2f} is outside low-high {low:.2f}-{high:.2f}",
                    "warning",
                ))
        if row["volume"] == 0:
            issues.append(Issue(
                symbol, row["date"], "zero_volume",
                "no volume reported although the price moved", "warning",
            ))
        if previous is not None:
            move = row["close"] / previous["close"] - 1
            if abs(move) > MAX_DAILY_MOVE:
                issues.append(Issue(
                    symbol, row["date"], "large_move",
                    f"close moved {move * 100:.1f}% in one day "
                    "(could be an unadjusted split)",
                    "warning",
                ))
            gap = (row["date"] - previous["date"]).days
            if gap > MAX_GAP_DAYS:
                issues.append(Issue(
                    symbol, row["date"], "gap", f"{gap} calendar days since the previous bar",
                    "warning",
                ))
        previous = row

    dropped = input_count - len(clean)
    usable, reason = True, None
    if len(clean) < MIN_ROWS:
        usable, reason = False, f"only {len(clean)} usable rows (need {MIN_ROWS})"
    elif dropped / input_count > MAX_DROPPED_SHARE:
        usable = False
        reason = (
            f"{dropped} of {input_count} rows were invalid "
            f"(limit {MAX_DROPPED_SHARE * 100:.0f}%)"
        )
    return QualityResult(symbol, clean, issues, input_count, usable, reason)