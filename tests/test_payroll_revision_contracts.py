import json

import pytest

from scripts.audit_payroll_revision_inputs import DEFINITIONS, parse


def market():
    definitions = json.loads(DEFINITIONS.read_text())["definitions"]
    row = {
        "ticker": "KXJOBREVISIONS-26DEC04-T-50000",
        "event_ticker": "KXJOBREVISIONS-26DEC04",
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "no",
        "strike_type": "greater",
        "floor_strike": -50000,
        "rules_primary": "If the U.S. two-month net payroll revision published in the Bureau of Labor Statistics’ initial Employment Situation report covering November 2026 is above -50,000, then the market resolves to Yes.",
        "rules_secondary": definitions["KXJOBREVISIONS"],
    }
    return row, definitions


def test_combined_first_report_definition_required():
    row, definitions = market()
    assert parse(row, definitions)["target"] == "2026-11"
    row["rules_secondary"] = ""
    with pytest.raises(ValueError, match="definition_conflict"):
        parse(row, definitions)


def test_any_update_contract_is_not_a_two_month_sum():
    row, definitions = market()
    row["ticker"] = "KXJOBREVISION-25JUL-U50000"
    with pytest.raises(ValueError, match="unsupported_any_update"):
        parse(row, definitions)
