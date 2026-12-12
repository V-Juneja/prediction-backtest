from scripts.kalshi_tournament_replay import replay


def test_entry_at_next_tip_is_excluded_and_later_quotes_not_hunted():
    markets = {"T": {"result": "yes", "settlement_ts": "2027-01-01T00:00:00Z"}}
    state = {"decision": 0, "next_game_start": 7200, "probabilities": {"model": {"A": 0.9}}}
    events = [
        {
            "event": "E",
            "season": 2026,
            "contracts": [{"ticker": "T", "team": "A"}],
            "decisions": [state],
        }
    ]
    spec = {"models": ["model"], "minimum_net_edge": 0.05}
    orders, _, _ = replay(events, markets, {"T": {7200: (0.4, 0.41)}}, spec)
    assert not orders["model"]
    orders, _, _ = replay(events, markets, {"T": {3600: (0.89, 0.9), 5400: (0.4, 0.41)}}, spec)
    assert not orders["model"]
    orders, _, _ = replay(events, markets, {"T": {3600: (0.4, 0.41)}}, spec)
    assert len(orders["model"]) == 1
