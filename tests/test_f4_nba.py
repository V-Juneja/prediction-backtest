import numpy as np
import pandas as pd
import pytest

from pp.forecasters.base import ForecasterUnavailable
from pp.forecasters.f4_nba import NBAForecaster


def test_nba_matching_and_availability(tmp_path):
    path = tmp_path / "export.csv"
    pd.DataFrame(
        [
            {
                "home_team": "BOS",
                "away_team": "NYK",
                "game_date": "2026-11-29",
                "home_p": 0.7,
                "available_ts": "2026-11-29T18:00Z",
                "trained_through_ts": "2026-11-28T00:00Z",
                "game_start_ts": "2026-11-29T23:00Z",
            }
        ]
    ).to_csv(path, index=False)
    current = pd.DataFrame(
        {
            "question": [
                "Will BOS beat NYK on 2026-11-29?",
                "Will NYK beat BOS on 2026-11-29?",
                "Will BOS beat NYK on 2026-11-29?",
                "unknown",
            ],
            "category": ["NBA", "NBA", "NBA", "other"],
            "market_p": [0.5] * 4,
            "snapshot_ts": pd.to_datetime(["2026-11-29T19:00Z"] * 2 + ["2026-11-29T17:00Z"] * 2),
        }
    )
    model = NBAForecaster(path).fit(current)
    np.testing.assert_allclose(model.predict(current), [0.7, 0.3, 0.5, 0.5])
    np.testing.assert_allclose(NBAForecaster().predict(current.iloc[3:]), [0.5])
    with pytest.raises(ForecasterUnavailable):
        NBAForecaster().predict(current.iloc[:1])
    path.write_text("home_team,home_p\nBOS,.7\n")
    with pytest.raises(ForecasterUnavailable, match="provenance"):
        NBAForecaster(path).predict(current.iloc[:1])
