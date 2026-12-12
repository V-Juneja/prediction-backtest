import json
from copy import deepcopy

import numpy as np

from scripts import kalshi_lead_lag_replay as suite


def quotes():
    start = 1735689600
    leader = {}
    follower = {}
    for i in range(48):
        a = 0.5 + 0.2 * np.sin(i)
        b = 0.5 + 0.2 * np.sin(i - 2)
        leader[start + i * 3600] = (a - 0.005, a + 0.005, 100)
        follower[start + i * 3600] = (b - 0.005, b + 0.005, 50)
    return leader, follower


def test_future_prices_do_not_enter_lead_lag_regression():
    leader, follower = quotes()
    ts = min(leader) + 24 * 3600
    fit = suite.regression(leader, follower, ts)
    changed = deepcopy(follower)
    for t in changed:
        if t > ts:
            changed[t] = (0.01, 0.02, 99999)
    assert fit is not None
    assert fit == suite.regression(leader, changed, ts)


def test_missing_future_exit_does_not_choose_another_entry(tmp_path, monkeypatch):
    leader, follower = quotes()
    markets = {
        t: {
            "event_ticker": "E",
            "close_time": "2025-01-10T00:00:00Z",
            "settlement_ts": "2025-01-11T00:00:00Z",
        }
        for t in ("T-LEADER", "T-FOLLOWER")
    }
    data = {"T-LEADER": leader, "T-FOLLOWER": follower}
    monkeypatch.setattr(suite, "load", lambda: (markets, data, {}, []))
    monkeypatch.setattr(suite, "OUT", tmp_path / "base")
    suite.main()
    signals = json.loads((suite.OUT / "signals.json").read_text())
    assert len(signals) == 1
    selected = signals[0]
    del data[selected["follower"]][selected["exit"]]
    monkeypatch.setattr(suite, "OUT", tmp_path / "missing")
    suite.main()
    missing = json.loads((suite.OUT / "unpriced_entries.json").read_text())
    assert len(missing) == 1
    assert missing[0]["entry"] == selected["entry"]
    assert missing[0]["follower"] == selected["follower"]
