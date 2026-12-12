import pytest

from scripts.audit_ppi_inputs import SECONDARY, parse, prepare


def market():
    return {
        "ticker": "KXUSPPI-26NOV13-T0.3",
        "event_ticker": "KXUSPPI-26NOV13",
        "rules_primary": "If US PPI MoM for October 2026 is strictly above \n0.3\n, then the market resolves to Yes.",
        "rules_secondary": SECONDARY,
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "no",
        "expiration_value": "0.3",
        "floor_strike": 0.3,
    }


def test_threshold_is_strict_and_explicit_underlying_is_required():
    m = market()
    assert parse(m)["threshold"] == "0.3"
    m["rules_secondary"] = ""
    with pytest.raises(ValueError, match="missing_explicit"):
        parse(m)


def test_revised_value_or_source_schedule_conflict_is_not_repaired():
    m = market()
    data = {
        "first_releases": {
            "PPIFIS": [
                {
                    "target": "2026-10",
                    "vintage": "2026-11-13",
                    "change": {"headline": "0.4"},
                    "available": 999,
                }
            ]
        }
    }
    admitted, rejected = prepare({m["ticker"]: m}, data)
    assert not admitted
    assert rejected[0]["reason"] == "first_release_settlement_conflict"
    data["first_releases"]["PPIFIS"][0]["change"]["headline"] = "0.3"
    admitted, rejected = prepare({m["ticker"]: m}, data)
    assert len(admitted) == 1
    assert not rejected
    data["first_releases"]["PPIFIS"][0]["vintage"] = "2026-11-14"
    assert (
        prepare({m["ticker"]: m}, data)[1][0]["reason"] == "contract_source_release_date_mismatch"
    )
