import pandas as pd

from scripts.kalshi_tournament_inputs import round_candidates


def games(next_start):
    rows = []
    for series in range(8):
        for game in range(4):
            rows.append(
                {
                    "game_id": f"{series}-{game}",
                    "home_team": f"h{series}",
                    "away_team": f"a{series}",
                    "home_score": 100,
                    "away_score": 90,
                    "date": pd.Timestamp(1000 - 36 * 3600, unit="s", tz="UTC"),
                    "available": pd.Timestamp(1000, unit="s", tz="UTC"),
                }
            )
    rows.append(
        {
            "game_id": "next",
            "home_team": "h0",
            "away_team": "h1",
            "home_score": 100,
            "away_score": 90,
            "date": pd.Timestamp(next_start, unit="s", tz="UTC"),
            "available": pd.Timestamp(next_start + 36 * 3600, unit="s", tz="UTC"),
        }
    )
    return pd.DataFrame(rows)


def test_round_overlap_blocks_entry_even_when_scores_are_not_yet_available():
    admitted, rejected = round_candidates(games(900))
    assert [r["round"] for r in admitted] == [1]
    assert any(
        r["round"] == 2 and r["reason"] == "no_delayed_entry_before_next_round_game"
        for r in rejected
    )


def test_clean_completed_round_admitted_before_next_tip():
    admitted, _ = round_candidates(games(10000))
    assert [r["round"] for r in admitted] == [1, 2]
    assert admitted[1]["decision"] == 1000
    assert admitted[1]["next_game_start"] == 10000
    changed = games(10000)
    changed.loc[changed.game_id == "next", ["home_score", "away_score"]] = [0, 200]
    assert round_candidates(changed)[0] == admitted
