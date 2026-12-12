from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from scripts.collect_dol_claims_vintages import parse_first_page
from scripts.kalshi_claims_calendar import features, forecasts


def synthetic_releases(count=28):
    first = datetime(2026, 1, 3, tzinfo=UTC)
    result = []
    for i in range(count):
        target = first + timedelta(weeks=i)
        publication = target + timedelta(days=5, hours=13, minutes=30)
        result.append(
            {
                "target": target.date().isoformat(),
                "publication_date": publication.date().isoformat(),
                "published": int(publication.timestamp()),
                "available": int((publication + timedelta(days=1)).timestamp()),
                "actual": 200000 + 1000 * (i % 5),
            }
        )
    return result


def test_parser_selects_first_sa_headline_not_revised_or_unadjusted():
    text = "8:30 A.M. (Eastern) Thursday, January 8, 2026 In the week ending January 3, the advance figure for seasonally adjusted initial claims was 208,000, a decrease from a revised 222,000. UNADJUSTED DATA 999,999"
    row = parse_first_page(text)
    assert row["actual"] == 208000
    assert row["target"] == "2026-01-03"
    assert row["available"] - row["published"] == 86400
    with pytest.raises(ValueError):
        parse_first_page(text.replace("January 3", "January 4"))
    with pytest.raises(ValueError):
        parse_first_page(text.replace("seasonally adjusted", "unadjusted"))


def test_current_future_and_unavailable_labels_cannot_change_forecast():
    releases = synthetic_releases()
    day = datetime.fromisoformat(releases[-2]["publication_date"]).replace(tzinfo=UTC)
    event = dict(
        releases[-2], decision=int((day - timedelta(days=1) + timedelta(hours=12)).timestamp())
    )
    spec = {
        "minimum_train_examples": 5,
        "minimum_prequential_calibration_errors": 3,
        "ridge_alpha": 10,
        "models": ["calendar_ridge", "trailing4_control", "autoregressive_ridge_control"],
    }
    first, _ = forecasts(releases, [event], {}, spec)
    assert len(first) == 1
    altered = deepcopy(releases)
    altered[-2]["actual"] = 9000000
    altered[-1]["actual"] = 1
    second, _ = forecasts(altered, [event], {}, spec)
    assert first[0]["models"] == second[0]["models"]


def test_features_abstain_on_week_gap_and_respect_availability():
    releases = synthetic_releases(8)
    current = deepcopy(releases[-1])
    current["decision"] = releases[-1]["published"] - 86400
    assert features(current, releases, {}) is not None
    missing = releases[:3] + releases[4:]
    assert features(current, missing, {}) is None
    delayed = deepcopy(releases)
    delayed[-2]["available"] = current["decision"] + 1
    assert features(current, delayed, {}) is None
