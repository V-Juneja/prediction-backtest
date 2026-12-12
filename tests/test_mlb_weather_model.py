from scripts.audit_mlb_weather_contracts import parse_rule
from scripts.kalshi_mlb_weather_model import elo_features


def test_future_result_cannot_change_prior_elo_forecast():
    config = {"initial": 1500, "offseason_carry": 0.75, "home_advantage_points": 35, "k": 20}
    label = {"game_pk": 1, "home_team": 112, "away_team": 145, "home_win": 1, "label_available": "2026-04-03T12:00:00Z"}
    decisions = [{"game_pk": 2, "home_team": 112, "away_team": 145, "decision": "2026-04-02T12:00:00Z"}, {"game_pk": 3, "home_team": 112, "away_team": 145, "decision": "2026-04-04T12:00:00Z"}]
    first = elo_features([label], decisions, config)
    changed = elo_features([dict(label, home_win=0)], decisions, config)
    assert first[2] == changed[2]
    assert first[3]["elo_log_odds"] != changed[3]["elo_log_odds"]


def test_contract_original_time_uses_eastern_offset():
    rule = "If Chicago C wins the Milwaukee vs Chicago C professional baseball game originally scheduled for Aug 11, 2026 at 2:20 PM EDT, then the market resolves to Yes."
    name, pair, start = parse_rule(rule)
    assert name == "Chicago C" and pair == "Milwaukee vs Chicago C"
    assert start.isoformat() == "2026-08-11T18:20:00+00:00"
