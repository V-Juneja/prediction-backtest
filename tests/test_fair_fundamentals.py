from datetime import UTC, datetime

import pytest

from scripts.extract_fair_fundamentals import captured_rows


def test_capture_time_controls_availability_and_nonincumbent_table_selection():
    payload = b"Biden Running\nJuly 25, 2024 1.70 4.54 4 51.39 49.74\nBiden Not Running\nJuly 25, 2024 1.70 4.54 4 49.28 47.26\nVP is the share"
    row = captured_rows(payload, "20240823175749")[0]
    assert row["democratic_two_party_share"] == 49.28
    assert row["available"] == int(datetime(2024, 8, 23, 17, 57, 49, tzinfo=UTC).timestamp()) + 3600
    with pytest.raises(ValueError, match="Future"):
        captured_rows(payload, "20240723175749")


def test_ambiguous_tables_fail_closed():
    with pytest.raises(ValueError, match="Ambiguous"):
        captured_rows(b"Biden Not Running Biden Not Running", "20240823175749")
