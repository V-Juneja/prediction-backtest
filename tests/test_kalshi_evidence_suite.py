import json

from scripts import kalshi_evidence_suite as suite


def test_archive_loader_excludes_closed_quotes(monkeypatch):
    market = {
        "ticker": "T-X",
        "open_time": "2024-01-01T00:00:00+00:00",
        "close_time": "2024-01-01T01:00:00+00:00",
        "settlement_ts": "2024-01-01T02:00:00+00:00",
        "result": "yes",
    }
    start = suite.timestamp(market["open_time"])

    def bar(ts):
        return {
            "end_period_ts": ts,
            "yes_bid": {"close": 0.49},
            "yes_ask": {"close": 0.51},
            "volume": 10,
        }

    records = [
        (json.dumps({"markets": [market]}).encode(), {"url": "/historical/markets", "sha256": "a"}),
        (
            json.dumps(
                {
                    "ticker": "T-X",
                    "candlesticks": [bar(start + 1800), bar(start + 3600), bar(start + 5400)],
                }
            ).encode(),
            {"url": "/candlesticks", "sha256": "b"},
        ),
    ]

    class Store:
        def iter_records(self, source):
            return iter(records)

    monkeypatch.setattr(suite, "RawStore", Store)
    _, quotes, quality, _ = suite.load()
    assert list(quotes["T-X"]) == [start + 1800]
    assert quality["outside_lifetime"] == 2


def test_payoff_solver_and_basket_do_not_use_realized_winner():
    rules = ["less than 70", "between 70-79", "greater than 79"]
    markets = {
        f"KXHIGHNY-X-{i}": {
            "rules_primary": r,
            "result": "yes" if i == 0 else "no",
            "event_ticker": "E",
            "settlement_ts": "2025-01-01T00:00:00+00:00",
        }
        for i, r in enumerate(rules)
    }
    quotes = {t: {1: (0.09, 0.10, 100)} for t in markets}
    orders, checks = suite.structural(markets, quotes)
    assert checks["constraint_solver_positive"] == 1
    assert len(orders["complete_yes:KXHIGHNY"]) == 1
    for m in markets.values():
        m["result"] = "no" if m["result"] == "yes" else "yes"
    changed, changed_checks = suite.structural(markets, quotes)
    assert checks == changed_checks
    original = orders["complete_yes:KXHIGHNY"][0]
    modified = changed["complete_yes:KXHIGHNY"][0]
    assert original.entered == modified.entered
    assert [l.price for l in original.legs] == [l.price for l in modified.legs]
