from copy import deepcopy

import pytest

from scripts.kalshi_winner_qualification import bundle_payoff, parse, prepare


def market(series, team, code="BOS"):
    title = "Finals" if series == "KXNBA" else "Eastern Conference Championship"
    return {
        "ticker": f"{series}-26-{code}",
        "event_ticker": f"{series}-26",
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "no",
        "open_time": "2025-12-01T00:00:00Z",
        "close_time": "2026-06-01T00:00:00Z",
        "settlement_ts": "2026-06-02T00:00:00Z",
        "rules_primary": f"If {team} wins the 2026 Pro Basketball {title}, then the market resolves to Yes.",
    }


def events():
    return {"KXNBA-26": {"sub_title": "2026"}, "KXNBAEAST-26": {"sub_title": "2025-26"}}


def test_normal_sports_implication_is_not_full_contract_guarantee():
    assert min(bundle_payoff(w, q) for w, q in ((0, 0), (0, 1), (1, 1))) == 1
    assert bundle_payoff(1, 0) == 0
    assert bundle_payoff(0.75, 0.5) < 1
    with pytest.raises(ValueError):
        bundle_payoff(2, 0)


def test_season_and_conference_must_be_verified_not_just_team_name():
    m = market("KXNBAEAST", "Boston")
    assert parse(m, events()) is not None
    wrong = deepcopy(m)
    wrong["ticker"] = "KXNBAEAST-26-DAL"
    wrong["rules_primary"] = wrong["rules_primary"].replace("Boston", "Dallas")
    assert parse(wrong, events()) is None
    assert parse(m, {"KXNBAEAST-26": {"sub_title": "2024-25"}}) is None


def test_actual_exception_labels_are_retained_not_outcome_filtered():
    w = market("KXNBA", "Boston")
    q = market("KXNBAEAST", "Boston")
    w["result"] = "yes"
    q["result"] = "no"
    relations, excluded = prepare({w["ticker"]: w, q["ticker"]: q}, events())
    assert len(relations) == 1
    assert relations[0]["observed_normal_relation_violation"] is True
    assert relations[0]["exception_stress_minimum_payout"] == 0
    assert not excluded
