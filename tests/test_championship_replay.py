from scripts.kalshi_championship_model import ORDER, championship_probabilities, known_series
from scripts.kalshi_championship_replay import replay
from scripts.kalshi_nba_series_inputs import rating_snapshots
from tests.test_nba_series_inputs import PARAMS, games


def test_future_scores_cannot_change_title_forecast():
    frame = games()
    cutoff = int(frame.iloc[0].available.timestamp())
    bracket = {
        "conferences": {
            conf: {str(s): t for s, t in zip(ORDER, teams, strict=True)}
            for conf, teams in [("East", "ABCDEFGH"), ("West", "IJKLMNOP")]
        }
    }

    def forecast(d):
        return championship_probabilities(
            bracket, rating_snapshots(d, [cutoff], PARAMS)[cutoff], known_series(d, cutoff), PARAMS
        )

    before = forecast(frame)
    frame.loc[1, "home_score"] = 999
    assert forecast(frame) == before


def test_first_quote_no_edge_abstains_and_event_cap_groups_all_teams():
    event = {
        "event": "NBA-TITLE:2025",
        "season": 2025,
        "contracts": [{"ticker": "T", "team": "A"}],
        "decisions": [{"decision": 0, "probabilities": {"M": {"A": 0.5}}}],
    }
    spec = {"models": ["M"], "minimum_net_edge": 0.05}
    quotes = {"T": {3600: (0.48, 0.52), 7200: (0.1, 0.12)}}
    orders, predictions, _ = replay([event], {"T": {"result": "yes"}}, quotes, spec)
    assert not orders
    assert len(predictions) == 1
    quotes["T"][3600] = (0.1, 0.12)
    orders, _, _ = replay(
        [event], {"T": {"result": "yes", "settlement_ts": "2025-01-01T00:00:00Z"}}, quotes, spec
    )
    assert orders["M"][0].event == "NBA-TITLE:2025"
