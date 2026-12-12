"""Strict dated retail/component data formats and first-release ratio bounds."""

import csv
import io
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from scripts.kalshi_ppi_model import holidays


def parse_csv(payload, series, vintage):
    datetime.fromisoformat(vintage)
    reader = csv.reader(io.StringIO(payload.decode("utf-8-sig")))
    if next(reader, None) != ["observation_date", series + "_" + vintage.replace("-", "")]:
        raise ValueError("Unexpected publisher series/vintage header")
    rows = []
    seen = set()
    for row in reader:
        if len(row) != 2:
            raise ValueError("Invalid observation shape")
        day = datetime.fromisoformat(row[0]).date()
        if row[0] in seen or not "2010-01-01" <= row[0] <= min(vintage, "2026-11-30"):
            raise ValueError("Duplicate/out-of-range observation")
        if series in ("RSAFS", "TOTALSA") and day.day != 1:
            raise ValueError("Monthly observation must start month")
        if row[1] not in ("", "."):
            value = Decimal(row[1])
            if not value.is_finite() or value <= 0:
                raise ValueError("Positive finite component/retail level required")
        seen.add(row[0])
        rows.append(row)
    return rows


def retail_change(current, previous):
    a, b = Decimal(current), Decimal(previous)
    if not all(v.is_finite() and v > Decimal(".5") for v in (a, b)):
        raise ValueError("Positive retail levels above rounding half-unit required")
    # Census reports levels rounded to millions of dollars. CSV trailing zeros
    # must not be treated as added measurement precision.
    half = Decimal(".5")
    low = 100 * ((a - half) / (b + half) - 1)
    high = 100 * ((a + half) / (b - half) - 1)
    x, y = [v.quantize(Decimal(".1"), rounding=ROUND_HALF_UP) for v in (low, high)]
    return {
        "raw_change": str(100 * (a / b - 1)),
        "low": str(low),
        "high": str(high),
        "headline": str(abs(x) if x == 0 else x) if x == y else None,
    }


def decision(release_date):
    day = datetime.fromisoformat(release_date) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    if day.date().isoformat() in holidays():
        return None
    return int(day.replace(hour=23, tzinfo=UTC).timestamp())
