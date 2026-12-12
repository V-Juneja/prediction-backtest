from pp.research.replay import simulate
from scripts.kalshi_joint_poll_replay import replay


def test_national_and_state_share_one_cap_and_one_order_each():
    contracts = [
        {"ticker": "N", "jurisdiction": "US", "party": "Democratic"},
        {"ticker": "S", "jurisdiction": "PA", "party": "Democratic"},
    ]
    markets = {t: {"result": "yes", "settlement_ts": "2030-01-01T00:00:00Z"} for t in ("N", "S")}
    quotes = {t: {3600: (0.48, 0.5), 90000: (0.48, 0.5), 176400: (0.48, 0.5)} for t in markets}
    forecasts = [
        {
            "decision": d,
            "model": "M",
            "p_dem": {"US": 0.9, "PA": 0.9},
            "observed_jurisdictions": ["US", "PA"],
        }
        for d in (0, 86400, 172800)
    ]
    spec = {"models": ["M"], "minimum_net_edge": 0.05, "portfolio_event": "shared_election"}
    orders, _, _ = replay(contracts, markets, quotes, forecasts, spec)
    assert len(orders["M"]) == 2
    assert {o.event for o in orders["M"]} == {"shared_election"}
    stats, rows = simulate(orders["M"], event_cap=10)
    assert sum(r["cost"] for r in rows) <= 10 and stats["skipped"] >= 1


def test_first_quote_abstains_instead_of_buying_later_cheaper_quote():
    contracts = [{"ticker": "N", "jurisdiction": "US", "party": "Democratic"}]
    forecasts = [
        {"decision": 0, "model": "M", "p_dem": {"US": 0.5}, "observed_jurisdictions": ["US"]}
    ]
    orders, predictions, _ = replay(
        contracts,
        {"N": {"result": "yes"}},
        {"N": {3600: (0.48, 0.52), 7200: (0.1, 0.12)}},
        forecasts,
        {"models": ["M"], "minimum_net_edge": 0.05, "portfolio_event": "shared"},
    )
    assert not orders and len(predictions) == 1
