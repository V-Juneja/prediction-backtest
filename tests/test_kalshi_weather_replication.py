"""New API schema and invalid quote boundaries must preserve replay semantics."""

import json

from scripts import kalshi_weather_replication as replication


def test_current_schema_quotes_fail_closed(monkeypatch):
    market = {
        "ticker": "TEST",
        "open_time": "2026-10-07T00:00:00Z",
        "close_time": "2026-10-08T00:00:00Z",
        "settlement_ts": "2026-10-08T01:00:00Z",
        "result": "yes",
    }
    start = replication.timestamp(market["open_time"])

    def bar(ts, bid, ask, volume="1.00"):
        return {
            "end_period_ts": ts,
            "yes_bid": {"close_dollars": bid},
            "yes_ask": {"close_dollars": ask},
            "volume_fp": volume,
        }

    records = [
        (json.dumps({"markets": [market]}).encode(), {"kind": "markets", "sha256": "metadata"}),
        (
            json.dumps(
                {
                    "candlesticks": [
                        bar(start + 3600, ".45", ".48"),
                        bar(start + 7200, "NaN", ".48"),
                        bar(start + 10800, ".45", ".48", "0"),
                        bar(start + 86400, ".45", ".48"),
                    ]
                }
            ).encode(),
            {"kind": "candles", "ticker": "TEST", "sha256": "candles"},
        ),
        (b"not json", {"kind": "forecast", "http_status": 404, "sha256": "missing"}),
    ]

    class Store:
        def iter_records(self, source):
            return iter(records if source == replication.SOURCE else [])

    monkeypatch.setattr(replication, "RawStore", Store)
    monkeypatch.setattr(replication, "observations", lambda: ({}, []))
    markets, quotes, *_, quality = replication.inputs()
    assert set(markets) == {"TEST"}
    assert quotes == {"TEST": {start + 3600: (0.45, 0.48, 1.0)}}
    assert quality["http_error"] == 1
    assert quality["ineligible_quote"] == 3
