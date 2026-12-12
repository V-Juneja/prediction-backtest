from datetime import datetime

import pytest

from scripts.extract_gdpnow_workbook import parse_archive


def row(issued=datetime(2024, 10, 29), release=datetime(2024, 10, 30)):
    values = [None] * 36
    values[0:2] = [issued, datetime(2024, 9, 30)]
    values[27] = 2.7
    values[31:33] = [2.824836, release]
    return values


def test_source_positions_and_unrounded_values_preserved():
    forecasts, releases = parse_archive([row()])
    assert forecasts[0]['source_row'] == 2
    assert forecasts[0]['available_assumed'] == '2024-10-30T00:00:00-04:00'
    assert releases[0]['advance_saar_percent'] == 2.824836
    assert forecasts[0]['before_stated_release']


def test_same_day_issue_is_flagged_not_silently_admitted():
    forecasts, _ = parse_archive([row(issued=datetime(2024, 10, 30))])
    assert not forecasts[0]['before_stated_release']


def test_conflicting_release_dates_and_duplicate_forecasts_fail():
    with pytest.raises(ValueError, match='Conflicting release'):
        parse_archive([row(), row(release=datetime(2024, 10, 31))])
    with pytest.raises(ValueError, match='Duplicate forecast'):
        parse_archive([row(), row()])
