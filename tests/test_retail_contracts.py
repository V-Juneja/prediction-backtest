from scripts.audit_retail_inputs import LEGACY_DEFINITION, parse


def market():
    return {
        "ticker": "RETAIL-23AUG-T0.5",
        "event_ticker": "RETAIL-23AUG",
        "rules_primary": "If retail sales grow by more than 0.5% in August 2023, then the market resolves to Yes.",
        "rules_secondary": LEGACY_DEFINITION,
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "yes",
        "strike_type": "greater",
        "floor_strike": 0.5,
    }


def test_explicit_definition_is_required_separately_from_primary_threshold():
    m = market()
    assert parse(m)["definition_certified"]
    assert parse(m)["target"] == "2023-08"
    m["rules_secondary"] = ""
    assert not parse(m)["definition_certified"]
    m["rules_primary"] = (
        "If the United States retail sales MoM for August 2023 is above 0.5%, then the market resolves to Yes."
    )
    assert parse(m)["target"] == "2023-08"
    assert not parse(m)["definition_certified"]
