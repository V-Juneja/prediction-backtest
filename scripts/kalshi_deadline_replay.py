"""Original #5: nested Fed cut/hike deadline contracts, with explicit predicates.

Only exact rule templates are admitted. Contains no fuzzy event matching.
Hourly snapshots remain hypothetical, asynchronous, depth-free quotes.
"""

import json
import re
from collections import defaultdict
from datetime import datetime
from itertools import combinations
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/deadline_replay_v1")


def date_ordinal(text):
    for pattern in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, pattern).date().toordinal()
        except ValueError:
            pass
    raise ValueError("Unrecognized date")


def interval(m):
    rule = m.get("rules_primary", "").strip()
    cut = re.fullmatch(
        r"If the Federal Reserve cuts its target federal funds rate range at least once between (.+) and (.+), then the market resolves to Yes\.",
        rule,
    )
    if cut:
        return ("fed_target_cut", date_ordinal(cut.group(1)), date_ordinal(cut.group(2)))
    hike = re.fullmatch(
        r"If the Federal Reserve hikes again by (.+), then the market resolves to Yes\.", rule
    )
    if hike:
        # Same reference event and opening timestamp required for "again" contracts.
        family = "fed_hike:" + m.get("event_ticker", "") + ":" + m.get("open_time", "")
        return (
            family,
            datetime.fromisoformat(m["open_time"]).date().toordinal(),
            date_ordinal(hike.group(1)),
        )
    return None


def implies(a, b):
    """An occurrence in interval a implies occurrence in interval b."""
    return a[0] == b[0] and b[1] <= a[1] <= a[2] <= b[2]


def main():
    markets = {}
    bars = defaultdict(dict)
    hashes = set()
    for payload, meta in RawStore().iter_records("kalshi_strategy_extension"):
        d = json.loads(payload)
        hashes.add(meta["sha256"])
        if meta["url"].endswith("/historical/markets"):
            for m in d["markets"]:
                if m.get("result") in ("yes", "no"):
                    markets[m["ticker"]] = m
        elif "/candlesticks" in meta["url"]:
            t = d.get("ticker") or meta.get("ticker")
            for b in d["candlesticks"]:
                try:
                    bid = float(b["yes_bid"]["close"])
                    ask = float(b["yes_ask"]["close"])
                    ts = b["end_period_ts"]
                    if 0 < bid <= ask < 1 and ask - bid <= 0.05 and float(b.get("volume") or 0) > 0:
                        bars[t][ts] = (bid, ask)
                except (KeyError, ValueError, TypeError):
                    continue
    predicates = {t: interval(m) for t, m in markets.items()}
    admitted = {t: p for t, p in predicates.items() if p}
    orders = []
    relations = []
    checks = 0
    contradictions = []
    apparent = []
    for ta, tb in combinations(sorted(admitted), 2):
        pa, pb = admitted[ta], admitted[tb]
        if implies(pa, pb):
            narrow, broad = ta, tb
        elif implies(pb, pa):
            narrow, broad = tb, ta
        else:
            continue
        # Equal intervals are duplicate payoff diagnostics; include explicitly.
        relations.append({"narrow": narrow, "broad": broad, "family": admitted[narrow][0]})
        mn, mb = markets[narrow], markets[broad]
        if int(mb["result"] == "yes") + int(mn["result"] == "no") < 1:
            contradictions.append([narrow, broad])
            continue
        cutoff = min(
            timestamp(mn["close_time"]),
            timestamp(mb["close_time"]),
            timestamp(mn["settlement_ts"]),
            timestamp(mb["settlement_ts"]),
        )
        for ts in sorted(set(bars[narrow]) & set(bars[broad])):
            if ts >= cutoff:
                continue
            checks += 1
            price_b = bars[broad][ts][1]
            price_n = 1 - bars[narrow][ts][0]
            cost = price_b + price_n + fee(price_b) + fee(price_n)
            if price_b + price_n < 1:
                apparent.append(
                    {"narrow": narrow, "broad": broad, "ts": ts, "cost_after_fees": cost}
                )
            # Reserve another one cent per leg before declaring a qualifying signal.
            if cost + 0.02 < 1:
                legs = (
                    Leg(broad, "yes", price_b, float(mb["result"] == "yes")),
                    Leg(narrow, "no", price_n, float(mn["result"] == "no")),
                )
                orders.append(
                    Order(
                        "nested_deadlines",
                        admitted[narrow][0],
                        ts,
                        max(timestamp(m["settlement_ts"]) for m in (mn, mb)),
                        legs,
                    )
                )
                break
    results = []
    trades = []
    for slip in (0, 0.01, 0.02):
        stats, rows = simulate(orders, slippage=slip)
        stats.update(strategy="nested_deadlines", split="all_exploratory", slippage_per_leg=slip)
        results.append(stats)
        if slip == 0:
            trades = [dict(r, split="all_exploratory") for r in rows]
    manifest = {
        "scope": "Exact-template payoff diagnostic, not execution proof; no independent later-period test",
        "catalog_markets": len(markets),
        "admitted_contracts": len(admitted),
        "relations": len(relations),
        "pair_hour_checks": checks,
        "apparent_under_one_before_fees": len(apparent),
        "qualifying_signals": len(orders),
        "realized_payoff_contradictions": contradictions,
        "input_hashes": sorted(hashes),
        "caveats": [
            "Few underlying Fed paths; contract pairs are strongly dependent",
            "Hourly closes may be asynchronous or stale",
            "Generic fees and no depth/fill guarantees",
            "Again reference inferred from identical event and open time, not a historical rule-version archive",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("relations", relations),
        ("results", results),
        ("trades", trades),
        ("apparent_anomalies", apparent[:100]),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
