from scripts.kalshi_nba_series_replay import replay, terminal_probabilities


def setup():
    state = {
        "decision": 0,
        "phase": "preseries",
        "wins": [0, 0],
        "updated_ratings": [1600, 1400],
        "frozen_ratings": [1500, 1500],
        "first_home_team": "A",
    }
    event = {
        "event": "2025:A:B",
        "season": 2025,
        "teams": ["A", "B"],
        "decisions": [state],
        "contracts": [{"ticker": "T", "teams": ["A", "B"], "team": "A", "kind": "winner"}],
    }
    spec = {
        "models": ["fair_games_control"],
        "minimum_net_edge": 0.05,
        "elo": {"home_advantage": 65, "scale": 400},
    }
    return event, state, spec


def test_first_quote_abstention_cannot_hunt_later_edge():
    event, _, spec = setup()
    quotes = {"T": {3600: (0.48, 0.52), 7200: (0.1, 0.12)}}
    orders, predictions, _ = replay([event], {"T": {"result": "yes"}}, quotes, spec)
    assert not orders
    assert len(predictions) == 1
    assert predictions[0]["entry"] == 3600


def test_controls_and_canonical_exposure_event():
    event, state, spec = setup()
    markets = {"T": {"result": "yes", "settlement_ts": "2025-01-01T00:00:00Z"}}
    orders, _, _ = replay([event], markets, {"T": {3600: (0.1, 0.12)}}, spec)
    assert orders["fair_games_control"][0].event == "2025:A:B"
    a = terminal_probabilities(event, state, "updated_elo", spec)
    b = terminal_probabilities(event, state, "frozen_preseries_elo", spec)
    assert sum(p for (w, _), p in a.items() if w == 4) > sum(p for (w, _), p in b.items() if w == 4)
