"""Official individual forecasts, same-quarter dispersion and advance labels."""

import hashlib
import io
import json
import math
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import xlrd
from openpyxl import load_workbook

from pp.data.store import RawStore
from scripts.audit_gdp_contracts import headline
from scripts.retail_vintage_inputs import decision

ROOT = Path("data/derived/spf_dispersion_v1")
OUT = Path("reports/kalshi/spf_dispersion_v1")
SPEC = Path("experiments/specs/spf_dispersion_v1.json")
GDP = Path("data/derived/gdpnow_v1/workbook.json")


def growth(previous, current):
    if not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
        for v in (previous, current)
    ):
        return None
    value = 100 * ((current / previous) ** 4 - 1)
    if not math.isfinite(value):
        raise ValueError("Nonfinite individual GDP forecast")
    return value


def quarter_available(target):
    year, q = int(target[:4]), int(target[-1])
    return int(datetime(year + (q == 4), 1 if q == 4 else q * 3 + 1, 1, 1, tzinfo=UTC).timestamp())


def initial_realization(value, cell_type):
    if cell_type != xlrd.XL_CELL_NUMBER:
        return None
    if not math.isfinite(value):
        raise ValueError("Nonfinite numeric initial realization")
    return float(headline(value))


def main():
    records = {m["dataset"]: (p, m) for p, m in RawStore().iter_records("spf_dispersion_v1")}
    if set(records) != {"individual", "dispersion", "realizations", "documentation"}:
        raise ValueError("Missing official SPF source files")
    individual = load_workbook(io.BytesIO(records["individual"][0]), read_only=True, data_only=True)
    if individual.sheetnames != ["RGDP"]:
        raise ValueError("Unexpected individual forecast sheet")
    rows = list(individual["RGDP"].iter_rows(values_only=True))
    if rows[0][:6] != ("YEAR", "QUARTER", "ID", "INDUSTRY", "RGDP1", "RGDP2"):
        raise ValueError("Unexpected individual horizon headers")
    groups, seen = defaultdict(list), set()
    for row in rows[1:]:
        year, q, identity, _, previous, current, *_ = row
        if (
            any(not isinstance(v, (int, float)) or int(v) != v for v in (year, q, identity))
            or not 1 <= q <= 4
        ):
            raise ValueError("Invalid survey quarter/participant identity")
        key = int(year), int(q), int(identity)
        if key in seen:
            raise ValueError("Duplicate quarter/forecaster")
        seen.add(key)
        if year < 1992:
            continue
        value = growth(previous, current)
        if value is not None:
            groups[f"{int(year)}Q{int(q)}"].append(
                {
                    "id": int(identity),
                    "previous_level": previous,
                    "forecast_level": current,
                    "growth": value,
                }
            )
    book = load_workbook(io.BytesIO(records["dispersion"][0]), read_only=True, data_only=True)
    rows = list(book["D2"].iter_rows(values_only=True))
    if rows[9][:4] != ("Survey_Date(T)", "RGDP_P25_D2(T)", "RGDP_P75_D2(T)", "RGDP_D2(T)"):
        raise ValueError("Unexpected current-quarter dispersion schema")
    published = {r[0]: r[1:4] for r in rows[10:]}
    surveys, exclusions = {}, []
    for target, participants in sorted(groups.items()):
        if len(participants) < 10:
            exclusions.append({"target": target, "reason": "fewer_than_ten_participants"})
            continue
        values = [r["growth"] for r in participants]
        low, high = np.quantile(values, [0.25, 0.75], method="averaged_inverted_cdf")
        official = published.get(target)
        if (
            official is None
            or not all(isinstance(v, (int, float)) for v in official)
            or any(
                abs(a - b) > 0.00015 for a, b in zip((low, high, high - low), official, strict=True)
            )
        ):
            exclusions.append({"target": target, "reason": "published_growth_dispersion_conflict"})
            continue
        surveys[target] = {
            "target": target,
            "survey_available": quarter_available(target),
            "mean": float(np.mean(values)),
            "iqr": float(high - low),
            "p25": float(low),
            "p75": float(high),
            "participants": participants,
        }
    realbook = xlrd.open_workbook(
        file_contents=records["realizations"][0], encoding_override="iso-8859-1"
    )
    sheet = realbook.sheet_by_index(0)
    headers = sheet.row_values(0)
    column = headers.index("Realiz1")
    first = {}
    for i in range(1, sheet.nrows):
        label = sheet.cell_value(i, 0)
        match = re.fullmatch(r"(\d{4}):0([1-4])", label)
        if match:
            value = initial_realization(sheet.cell_value(i, column), sheet.cell(i, column).ctype)
            if value is not None:
                first[f"{match[1]}Q{match[2]}"] = value
    dates = json.loads(Path("experiments/specs/gdpnow_release_dates_v1.json").read_text())
    labels = []
    for row in json.loads(GDP.read_text())["releases"]:
        target = row["target"]
        actual = float(headline(row["advance_saar_percent"]))
        if target not in surveys:
            exclusions.append({"target": target, "reason": "missing_qualified_survey"})
            continue
        if target in first and actual != first[target]:
            exclusions.append(
                {
                    "target": target,
                    "reason": "initial_realization_source_conflict",
                    "archive_actual": actual,
                    "spf_initial": first[target],
                }
            )
            continue
        released = dates.get(target, {}).get("date", row["publication_date"])
        availability = int(
            (datetime.fromisoformat(released) + timedelta(days=1))
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .timestamp()
        )
        cutoff = decision(released)
        if cutoff is None or surveys[target]["survey_available"] > cutoff:
            exclusions.append(
                {"target": target, "reason": "unavailable_survey_or_holiday_decision"}
            )
            continue
        labels.append(
            {
                **surveys[target],
                "actual": actual,
                "release_date": released,
                "release_available": availability,
                "decision": cutoff,
                "cross_checked_initial": target in first,
            }
        )
    result = {
        "rows": labels,
        "surveys": surveys,
        "exclusions": exclusions,
        "raw_sha256": {k: m["sha256"] for k, (_, m) in records.items()},
        "gdp_archive_sha256": hashlib.sha256(GDP.read_bytes()).hexdigest(),
        "scope": "Same-quarter real GDP survey; conservative quarter-end availability proxy and retrospective source files",
    }
    ROOT.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / "inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps({"surveys": len(surveys), "labeled_rows": len(labels), "exclusions": exclusions})
    )


if __name__ == "__main__":
    main()
