import pytest

from scripts.audit_rain_amount_inputs import parse


def market(threshold="0.1", amount="0.10", result="no", event="RAINNYC-22JUN08"):
    return {
        "ticker": "T",
        "event_ticker": event,
        "rules_primary": f"If the number of inches of precipitation recorded at Central Park, New York on June 08, 2022 is strictly greater than {threshold} according to the NWS Daily Climate Report, then the market resolves to Yes.",
        "expiration_value": amount,
        "result": result,
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "settlement_ts": "2022-06-09T14:00:00Z",
    }


def test_strict_decimal_amount_boundary_and_leading_decimal():
    assert parse(market())["amount"] == "0.10"
    assert parse(market(threshold=".08", result="yes"))["threshold"] == "0.08"


def test_bad_rule_date_and_nonnumeric_values_are_not_reconstructed():
    for m in (market(threshold=""), market(amount="T"), market(event="RAINNYC-22JUN09")):
        with pytest.raises(ValueError):
            parse(m)
