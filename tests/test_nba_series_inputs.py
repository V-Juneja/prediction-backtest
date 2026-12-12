from copy import deepcopy

import pandas as pd

from scripts.kalshi_nba_series_inputs import rating_snapshots, series_decisions

PARAMS = {"initial": 1500, "season_regression": 0.72, "home_advantage": 65, "scale": 400, "k": 18}


def games():
    d = pd.DataFrame(
        [
            {
                "game_id": "1",
                "date": "2025-04-01T00:00Z",
                "home_team": "A",
                "away_team": "B",
                "home_score": 100,
                "away_score": 90,
                "neutral_site": 0,
                "season": 2025,
            },
            {
                "game_id": "2",
                "date": "2025-04-03T00:00Z",
                "home_team": "A",
                "away_team": "B",
                "home_score": 90,
                "away_score": 100,
                "neutral_site": 0,
                "season": 2025,
            },
        ]
    )
    d["date"] = pd.to_datetime(d.date, utc=True)
    d["available"] = d.date + pd.Timedelta(hours=36)
    return d


def test_ratings_wait_for_result_and_ignore_future_scores():
    d = games()
    before = int(d.iloc[0].available.timestamp()) - 1
    cutoff = before + 1
    altered = deepcopy(d)
    altered.loc[1, "home_score"] = 300
    assert rating_snapshots(d, [before], PARAMS)[before] == {}
    assert rating_snapshots(d, [cutoff], PARAMS) == rating_snapshots(altered, [cutoff], PARAMS)
    assert rating_snapshots(d, [cutoff], PARAMS)[cutoff]["A"] > 1500


def test_future_scores_do_not_change_earlier_series_states():
    d = games()
    altered = deepcopy(d)
    altered.loc[1, "home_score"] = 300
    states = series_decisions(d, ["A", "B"])
    changed = series_decisions(altered, ["A", "B"])
    assert states[:2] == changed[:2]
    assert states[1]["wins"] == [1, 0]
    assert states[1]["known_game_ids"] == ["1"]
