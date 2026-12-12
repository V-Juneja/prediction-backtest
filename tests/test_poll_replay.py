from pp.research.replay import simulate
from scripts.kalshi_poll_replay import replay


def test_states_share_one_exposure_cap_and_are_not_reentered():
    contracts = [{"ticker": t, "state": t, "party": "Democratic"} for t in ("AZ", "CA")]
    markets = {t: {"result": "yes", "settlement_ts": "2030-01-01T00:00:00Z"} for t in ("AZ", "CA")}
    quotes = {t: {3600: (0.48, 0.5), 90000: (0.48, 0.5), 176400: (0.48, 0.5)} for t in markets}
    forecasts = [
        {"decision": d, "model": "M", "state": s, "p_dem": 0.9}
        for d in (0, 86400, 172800)
        for s in ("AZ", "CA")
    ]
    spec = {"controls": ["M"], "minimum_net_edge": 0.05, "portfolio_event": "shared_election"}
    orders, _, _ = replay(contracts, markets, quotes, forecasts, spec)
    assert len(orders["M"]) == 2
    assert {o.event for o in orders["M"]} == {"shared_election"}
    stats, rows = simulate(orders["M"], event_cap=10)
    assert sum(r["cost"] for r in rows) <= 10
    assert stats["skipped"] >= 1


def test_no_later_price_hunting_after_first_quote():
    contracts = [{"ticker": "AZ", "state": "AZ", "party": "Democratic"}]
    forecasts = [{"decision": 0, "model": "M", "state": "AZ", "p_dem": 0.5}]
    orders, predictions, _ = replay(
        contracts,
        {"AZ": {"result": "yes"}},
        {"AZ": {3600: (0.48, 0.52), 7200: (0.1, 0.12)}},
        forecasts,
        {"controls": ["M"], "minimum_net_edge": 0.05, "portfolio_event": "shared"},
    )
    assert not orders
    assert len(predictions) == 1 and predictions[0]["entry"] == 3600
