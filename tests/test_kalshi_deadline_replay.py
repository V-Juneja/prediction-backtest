from scripts.kalshi_deadline_replay import implies, interval


def test_cut_interval_containment_and_unknown_predicate():
    def m(start, end):
        return {
            "rules_primary": f"If the Federal Reserve cuts its target federal funds rate range at least once between {start} and {end}, then the market resolves to Yes."
        }

    a = interval(m("August 05, 2024", "September 17, 2024"))
    b = interval(m("May 30, 2024", "January 29, 2025"))
    assert implies(a, b) and not implies(b, a)
    assert interval({"rules_primary": "A vaguely similar Fed event"}) is None


def test_hike_reference_must_match():
    a = {
        "rules_primary": "If the Federal Reserve hikes again by Jun 30, 2027, then the market resolves to Yes.",
        "event_ticker": "FEDHIKE",
        "open_time": "2026-01-06T03:00:00Z",
    }
    b = dict(
        a,
        rules_primary="If the Federal Reserve hikes again by Dec 31, 2027, then the market resolves to Yes.",
    )
    assert implies(interval(a), interval(b))
    b["open_time"] = "2025-01-06T03:00:00Z"
    assert not implies(interval(a), interval(b))
