from decimal import Decimal

from scripts.kalshi_range_replication import certify, parse, quote_parameters, yes


def contracts():
    return [
        {"op": "between", "values": [Decimal(100), Decimal("199.99")]},
        {"op": "above", "values": [Decimal("99.99")]},
        {"op": "above", "values": [Decimal("199.99")]},
    ]


def test_subcent_gap_invalidates_apparent_range_yes_guarantee():
    parsed = contracts()
    assert certify(parsed, ("yes", "no", "yes"))["minimum_payout"] == 0
    gap = Decimal("99.995")
    assert [yes(p, gap) for p in parsed] == [0, 1, 0]
    # The reverse direction still has a two-dollar minimum, including no data.
    proof = certify(parsed, ("no", "yes", "no"))
    assert proof["minimum_payout"] == 2
    assert proof["cases"][-1] == {"price": "no_data_all_NO", "payout": 2}


def test_exact_boundary_changes_guarantee_without_rounding_assumptions():
    parsed = contracts()
    parsed[1]["values"] = [Decimal(100)]
    assert certify(parsed, ("yes", "no", "yes"))["minimum_payout"] == 1
    assert certify(parsed, ("no", "yes", "no"))["minimum_payout"] == 1
    assert yes(parsed[0], Decimal(100)) == 1
    assert yes(parsed[1], Decimal(100)) == 0


def market():
    return {
        "market_type": "binary",
        "notional_value_dollars": "1.0000",
        "strike_type": "between",
        "floor_strike": 100,
        "cap_strike": 199.99,
        "close_time": "2026-10-05T16:00:00Z",
        "rules_secondary": "60 one-second BRTI observations",
        "rules_primary": "If the simple average of the sixty seconds of CF Benchmarks' Bitcoin Real-Time Index (BRTI) before 12 PM EDT is between 100-199.99 at 12 PM EDT on Oct 5, 2026, then the market resolves to Yes.",
    }


def test_definition_requires_matching_time_source_and_strike_metadata():
    m = market()
    first = parse(m)
    assert first is not None
    m["floor_strike"] = 99.99
    assert parse(m) is None
    m = market()
    m["close_time"] = "2026-10-05T17:00:00Z"
    assert parse(m) is None
    m = market()
    m["rules_secondary"] = "Different price source"
    assert parse(m)["signature"] != first["signature"]
    m = market()
    m["rules_primary"] = m["rules_primary"].replace("BRTI", "BRR")
    assert parse(m) is None


def test_quote_window_covers_open_trading_instead_of_ending_at_open():
    m = market()
    m["open_time"] = "2026-10-05T15:00:00Z"
    window = quote_parameters(m, {"period_interval_minutes": 1})
    assert window == {"start_ts": 1791212400, "end_ts": 1791215940, "period_interval": 1}
