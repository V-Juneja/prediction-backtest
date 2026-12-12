import pytest

from scripts.audit_joint_poll_contracts import parse


def base(ticker, event, rule):
    return {
        "ticker": ticker,
        "event_ticker": event,
        "rules_primary": rule,
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "result": "yes",
        "settlement_value_dollars": "1.0000",
    }


def test_split_electoral_state_is_not_treated_as_popular_vote_winner():
    m = base(
        "PRESPARTYME-24-D",
        "PRESPARTYME-24",
        "If Kamala Harris or another representative of the Democratic party wins Maine in the 2024 presidential election, then the market resolves to Yes.",
    )
    with pytest.raises(ValueError, match="split_allocation"):
        parse(m, {"ME": {"total": 4, "Democratic": 3, "Republican": 1}}, {}, {"ME": "Maine"})


def test_national_popular_vote_is_not_a_presidency_contract():
    m = base(
        "POPVOTE-24-R",
        "POPVOTE-24",
        "If Donald Trump or another representative of the Republican party wins the popular vote in the 2024 presidential election, then the market resolves to Yes.",
    )
    assert parse(m, {}, {"popular_vote_winner_party": "Republican"}, {})["jurisdiction"] == "US"
    m["rules_primary"] = m["rules_primary"].replace("the popular vote", "the Presidency")
    with pytest.raises(ValueError, match="linkage"):
        parse(m, {}, {"popular_vote_winner_party": "Republican"}, {})
