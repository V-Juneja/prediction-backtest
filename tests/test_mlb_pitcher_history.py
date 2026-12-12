from copy import deepcopy
from datetime import datetime, timezone

from scripts.audit_mlb_pitcher_history import pregame


def test_warmup_advisory_allowed_but_future_state_and_actual_pitch_rejected():
    feed = {"metaData": {"timeStamp": "20260811_220000"}, "gameData": {"status": {"codedGameState": "P", "abstractGameState": "Live"}}, "liveData": {"plays": {"allPlays": [{"about": {"isComplete": False}, "playEvents": []}]}}}
    start = datetime(2026, 8, 11, 22, 40, tzinfo=timezone.utc)
    assert pregame(feed, "20260811_220001", start)
    assert not pregame(feed, "20260811_215959", start)
    assert not pregame(feed, "20260811_224000", start)
    pitched = deepcopy(feed)
    pitched["liveData"]["plays"]["allPlays"][0]["playEvents"] = [{"isPitch": True}]
    assert not pregame(pitched, "20260811_220001", start)
    completed = deepcopy(feed)
    completed["liveData"]["plays"]["allPlays"][0]["about"]["isComplete"] = True
    assert not pregame(completed, "20260811_220001", start)
