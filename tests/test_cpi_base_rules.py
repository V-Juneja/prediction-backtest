import pytest

from scripts.audit_cpi_base_effects import parse, prepare


def market(percent="%"):
    return {
        "ticker": "T",
        "event_ticker": "CPIYOY-24OCT",
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "no",
        "expiration_value": "2.6",
        "settlement_ts": "2024-11-13T20:00:00Z",
        "rules_primary": f"If the Consumer Price Index (CPI) increases by more than 3.1{percent} in the twelve months ending October 2024 (as represented by the one-decimal place value reported by the Bureau of Labor Statistics), then the market resolves to Yes.",
    }


def test_explicit_primary_numbers_and_double_percent_typography():
    assert parse(market())["threshold"] == "3.1"
    assert parse(market("%%"))["duplicate_percent_typography"]
    broken = market()
    broken["rules_primary"] = broken["rules_primary"].replace("3.1%", "%")
    with pytest.raises(ValueError):
        parse(broken)


def test_missing_source_is_not_inferred_from_binary_fallback_labels():
    admitted, rejected = prepare({"T": market()}, {"first_releases": []})
    assert not admitted
    assert rejected[0]["reason"] == "no_first_release_index_or_year_ago_base"
