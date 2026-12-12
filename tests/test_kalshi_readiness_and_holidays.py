import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.kalshi_holiday_filter import blocked_dates, local_date, parse_calendar
from scripts.kalshi_strategy_readiness import cards


def test_all_original_ids_have_rules_and_explicit_gap_categories():
    ledger = json.loads(Path("reports/kalshi/evidence_suite_v1/strategy_ledger.json").read_text())
    rules = json.loads(Path("experiments/registry/strategy_rules_v1.json").read_text())
    result = cards(ledger, rules)
    assert len(result) == 100
    assert {r["id"] for r in result} == set(range(1, 101))
    assert all(len(r["rule"]) > 80 for r in result)
    for row in result:
        if row["evidence_status"] == "not_testable_with_current_inputs":
            assert row["required_unimplemented_products"]
        else:
            assert row["required_unimplemented_products"] == []
    rules["rules"].pop()
    with pytest.raises(ValueError, match="coverage mismatch"):
        cards(ledger, rules)


def test_official_calendar_cross_year_and_dc_exclusion():
    fixture = Path(__file__).parent / "fixtures/opm_holidays_2021_2026.html"
    holidays = parse_calendar(fixture.read_text())
    assert "2021-12-31" in holidays  # 2022 schedule's observed New Year
    assert "2022-12-31" not in holidays
    assert "2021-01-20" not in holidays  # DC-only inauguration
    assert holidays["2026-07-03"] == "Independence Day"
    with pytest.raises(ValueError, match="Missing annual"):
        parse_calendar("<table></table>")


def test_prior_weekday_filter_is_causal_and_uses_local_dates():
    blocked = blocked_dates({"2026-10-12": "Columbus Day", "2026-11-26": "Thanksgiving Day"})
    assert "2026-10-09" in blocked
    assert "2026-10-10" not in blocked
    assert "2026-11-25" in blocked
    assert "2026-11-27" not in blocked
    assert local_date(int(datetime(2026, 1, 1, 1, tzinfo=UTC).timestamp())) == "2025-12-31"
