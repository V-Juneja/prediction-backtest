import pytest

from scripts.retail_vintage_inputs import parse_csv, retail_change


def test_trailing_csv_decimal_zeros_do_not_add_census_precision():
    a = retail_change("100000", "100000")
    b = retail_change("100000.000", "100000.000")
    assert a == b
    assert a["headline"] == "0.0"


def test_rounding_boundary_remains_ambiguous():
    assert retail_change("100050", "100000")["headline"] is None


def test_series_vintage_future_and_duplicate_guards():
    payload = b"observation_date,RSAFS_20260317\n2026-02-01,100000\n"
    assert len(parse_csv(payload, "RSAFS", "2026-03-17")) == 1
    with pytest.raises(ValueError):
        parse_csv(payload, "TOTALSA", "2026-03-17")
    with pytest.raises(ValueError):
        parse_csv(payload.replace(b"2026-02-01", b"2026-04-01"), "RSAFS", "2026-03-17")
    with pytest.raises(ValueError):
        parse_csv(payload + b"2026-02-01,100000\n", "RSAFS", "2026-03-17")
