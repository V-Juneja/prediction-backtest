import pytest

from scripts.collect_ppi_vintages import parse_csv


def test_dated_publisher_series_header_is_required():
    payload = b"observation_date,PPIFIS_20260318\n2026-02-01,151.123\n"
    assert parse_csv(payload, "PPIFIS", "2026-03-18") == [["2026-02-01", "151.123"]]
    with pytest.raises(ValueError):
        parse_csv(payload, "PPIDES", "2026-03-18")
    with pytest.raises(ValueError):
        parse_csv(payload, "PPIFIS", "2026-03-19")


@pytest.mark.parametrize("row", ["2026-04-01,1", "2026-02-02,1", "2010-01-01,1\n2010-01-01,2"])
def test_invalid_future_or_duplicate_months_are_rejected(row):
    with pytest.raises(ValueError):
        parse_csv(
            ("observation_date,PPIFIS_20260318\n" + row + "\n").encode(), "PPIFIS", "2026-03-18"
        )
