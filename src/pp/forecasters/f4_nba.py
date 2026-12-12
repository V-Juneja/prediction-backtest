"""Read-only bridge for timestamped sports-analysis walk-forward exports.

No original files are imported/executed or altered. Existing retrospective CSVs
without availability timestamps are deliberately not accepted.
"""

import re

import numpy as np
import pandas as pd

from pp.config import get_secret
from pp.forecasters.base import ForecasterUnavailable, register

PATTERN = re.compile(r"Will ([A-Z]{2,3}) beat ([A-Z]{2,3}) on (\d{4}-\d{2}-\d{2})\?")


@register("f4_nba")
class NBAForecaster:
    requires_external = True

    def __init__(self, predictions_path=None):
        self.path = predictions_path or get_secret("PP_NBA_PREDICTIONS")
        self.predictions = None

    def fit(self, history):
        return self

    def _load(self):
        if not self.path:
            raise ForecasterUnavailable("F4 needs licensed timestamped sports-analysis export")
        frame = pd.read_csv(self.path)
        columns = {
            "home_team",
            "away_team",
            "game_date",
            "home_p",
            "available_ts",
            "trained_through_ts",
            "game_start_ts",
        }
        if not columns <= set(frame):
            raise ForecasterUnavailable("NBA export lacks required as-of provenance")
        for col in ("available_ts", "trained_through_ts", "game_start_ts"):
            frame[col] = pd.to_datetime(frame[col], utc=True, errors="raise")
            if frame[col].isna().any():
                raise ValueError("missing NBA timestamps")
        if (
            (frame.trained_through_ts >= frame.available_ts)
            | (frame.available_ts >= frame.game_start_ts)
        ).any():
            raise ValueError("NBA export must train before availability, before game start")
        if not np.isfinite(frame.home_p).all() or not frame.home_p.between(0, 1).all():
            raise ValueError("invalid NBA probability")
        self.predictions = frame

    def predict(self, current):
        result = current.market_p.to_numpy(float).copy()
        for i, (_, row) in enumerate(current.iterrows()):
            if str(row.get("category", "")).upper() != "NBA":
                continue
            match = PATTERN.fullmatch(str(row.get("question", "")))
            if match is None:
                continue
            if self.predictions is None:
                self._load()
            yes, opponent, date = match.groups()
            frame = self.predictions
            direct = frame.home_team.eq(yes) & frame.away_team.eq(opponent)
            reverse = frame.home_team.eq(opponent) & frame.away_team.eq(yes)
            candidates = frame[
                (direct | reverse)
                & frame.game_date.eq(date)
                & (frame.available_ts <= row.snapshot_ts)
                & (frame.game_start_ts > row.snapshot_ts)
            ]
            if not candidates.empty:
                latest = candidates.sort_values("available_ts").iloc[-1]
                result[i] = latest.home_p if latest.home_team == yes else 1 - latest.home_p
        return result
