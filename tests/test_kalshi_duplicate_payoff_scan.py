from scripts.kalshi_duplicate_payoff_scan import signature


def contract():
    return {
        "ticker": "A",
        "event_ticker": "EA",
        "market_type": "binary",
        "title": "Same dated event",
        "rules_primary": "Same official outcome at the specified date",
        "rules_secondary": "Same fallback source",
        "expected_expiration_time": "2026-01-02T00:00:00Z",
        "floor_strike": 10,
        "result": "yes",
    }


def test_duplicate_candidate_identity_ignores_winner_but_not_rule_or_strike():
    a = contract()
    b = dict(a, ticker="B", event_ticker="EB", result="no")
    assert signature(a) == signature(b)
    b["rules_secondary"] = "Different fallback source"
    assert signature(a) != signature(b)
    b = dict(a, floor_strike=11)
    assert signature(a) != signature(b)


def test_empty_or_undated_templates_are_not_admitted():
    m = contract()
    m["rules_primary"] = ""
    assert signature(m) is None
    m = contract()
    m.pop("expected_expiration_time")
    assert signature(m) is None
