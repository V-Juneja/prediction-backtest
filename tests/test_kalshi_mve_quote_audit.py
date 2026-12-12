from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_mve_quote_audit import eligible_quote


def test_trade_print_and_candle_low_are_not_available_ask():
    m = {
        "open_time": "2026-01-01T00:00:00Z",
        "close_time": "2026-01-01T01:00:00Z",
        "settlement_ts": "2026-01-01T02:00:00Z",
    }
    b = {
        "end_period_ts": timestamp("2026-01-01T00:30:00Z"),
        "volume": "66.66",
        "price": {"close": ".014"},
        "yes_bid": {"close": "0"},
        "yes_ask": {"close": "1", "low": ".014", "open": ".014"},
    }
    assert not eligible_quote(m, b)
    b["yes_bid"]["close"] = ".48"
    b["yes_ask"]["close"] = ".50"
    assert eligible_quote(m, b)
    b["end_period_ts"] = timestamp(m["close_time"])
    assert not eligible_quote(m, b)
