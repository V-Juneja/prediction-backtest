import pytest

from scripts.collect_cpi_vintages import parse_csv
from scripts.extract_cpi_vintages import shift, yoy_interval


def test_exact_vintage_headers_and_observation_cutoffs():
    good = b"observation_date,CPIAUCNS_20210101\n2020-11-01,260.229\n"
    assert parse_csv(good, "2021-01-01") == [["2020-11-01", "260.229"]]
    with pytest.raises(ValueError):
        parse_csv(good, "2020-01-01")
    with pytest.raises(ValueError):
        parse_csv(b"observation_date,CPIAUCNS_20210101\n2026-01-01,300\n", "2021-01-01")


def test_rounding_ambiguity_is_not_forced_to_an_outcome():
    assert yoy_interval("102.000", "100.000")["headline"] == "2.0"
    assert yoy_interval("102.050", "100.000")["headline"] is None
    assert shift("2025-01", -1) == "2024-12"
    assert shift("2025-12", 1) == "2026-01"
