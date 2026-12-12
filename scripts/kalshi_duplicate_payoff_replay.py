"""Original #10: exact-definition duplicates, costed common-quote diagnostic.

Scans all candidate metadata for coverage, then collects only resolved pairs
with recorded volume on both legs, since positive-volume bars are required by
this diagnostic. This is not a random or untouched sample and quotes lack depth.
"""

import argparse
import gzip
import hashlib
import json
import sqlite3
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_duplicate_payoff_scan import signature
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/duplicate_payoff_replay_v1")


def metadata(groups):
    wanted = {t for ticks in groups.values() for t in ticks}
    found = {}
    db = sqlite3.connect("file:data/kalshi_compact/catalog.sqlite?mode=ro", uri=True)
    for digest, path in db.execute("SELECT hash,path FROM pages"):
        pointers = [
            (t, i)
            for t, i in db.execute(
                "SELECT ticker,row_index FROM markets WHERE page_hash=?", (digest,)
            )
            if t in wanted
        ]
        if not pointers:
            continue
        raw = gzip.decompress(Path(path).read_bytes())
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Raw hash mismatch")
        rows = json.loads(raw)["markets"]
        for t, i in pointers:
            if rows[i]["ticker"] != t:
                raise ValueError("Index mismatch")
            found[t] = rows[i]
    db.close()
    return found


def main(allow_fetch=False):
    groups = json.loads(Path("reports/kalshi/duplicate_payoff_scan_v1/candidates.json").read_text())
    markets = metadata(groups)
    selected = []
    coverage = defaultdict(int)
    for key, tickers in sorted(groups.items()):
        for a, b in combinations(sorted(tickers), 2):
            ma, mb = markets[a], markets[b]
            if signature(ma) != key or signature(mb) != key:
                raise ValueError("Definition signature changed")
            coverage["candidate_pairs"] += 1
            if ma.get("result") not in ("yes", "no") or mb.get("result") not in ("yes", "no"):
                coverage["not_binary_resolved"] += 1
                continue
            if ma["result"] != mb["result"]:
                coverage["contradictory_results"] += 1
                continue
            if float(ma.get("volume_fp") or 0) <= 0 or float(mb.get("volume_fp") or 0) <= 0:
                coverage["no_recorded_volume_on_both_legs"] += 1
                continue
            start = max(timestamp(m["open_time"]) for m in (ma, mb))
            end = min(timestamp(m["close_time"]) for m in (ma, mb))
            if start >= end:
                coverage["no_lifetime_overlap"] += 1
                continue
            selected.append((key, a, b, start, end))
    store = RawStore()
    source = "kalshi_duplicate_payoff"
    cache = {}
    raw_hashes = []
    requested = 0
    for payload, meta in store.iter_records(source):
        cache[(meta["url"], json.dumps(meta["params"], sort_keys=True))] = json.loads(payload)
        raw_hashes.append(meta["sha256"])
    client = PoliteClient(min_interval=0.3)
    bars = defaultdict(dict)
    returned = defaultdict(set)
    for _, a, b, start, end in selected:
        for ticker in (a, b):
            for left in range(start, end, 4096 * 3600):
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
                params = {
                    "start_ts": left,
                    "end_ts": min(end, left + 4096 * 3600),
                    "period_interval": 60,
                }
                key = (url, json.dumps(params, sort_keys=True))
                if key not in cache:
                    if not allow_fetch:
                        raise RuntimeError(
                            "Missing cached duplicate candles; use --fetch to collect"
                        )
                    if requested >= 100:
                        raise RuntimeError("100-request run cap; rerun to resume")
                    response = client.get(url, params=params)
                    doc = response.json()
                    if not isinstance(doc.get("candlesticks"), list):
                        raise TypeError("Missing candle array")
                    store.write_raw(
                        source,
                        "candles-" + uuid4().hex,
                        response.content,
                        {"url": url, "params": params, "ticker": ticker},
                    )
                    cache[key] = doc
                    raw_hashes.append(hashlib.sha256(response.content).hexdigest())
                    requested += 1
                doc = cache[key]
                returned[ticker].add(doc.get("ticker"))
                for bar in doc["candlesticks"]:
                    try:
                        bid = float(bar["yes_bid"]["close"])
                        ask = float(bar["yes_ask"]["close"])
                        ts = bar["end_period_ts"]
                        if (
                            start <= ts < end
                            and 0 < bid <= ask < 1
                            and ask - bid <= 0.05
                            and float(bar.get("volume") or 0) > 0
                        ):
                            bars[ticker][ts] = (bid, ask)
                    except (KeyError, TypeError, ValueError):
                        continue
        print("Collected", a, b, flush=True)
    orders = []
    checks = 0
    apparent = []
    alias_pairs = 0
    for key, a, b, start, end in selected:
        if len(returned[a]) == 1 and None not in returned[a] and returned[a] == returned[b]:
            alias_pairs += 1
            continue
        for ts in sorted(set(bars[a]) & set(bars[b])):
            checks += 1
            options = []
            for yes, no in ((a, b), (b, a)):
                yp = bars[yes][ts][1]
                np = 1 - bars[no][ts][0]
                cost = yp + np + fee(yp) + fee(np)
                if yp + np < 1:
                    apparent.append({"yes": yes, "no": no, "ts": ts, "cost_after_fees": cost})
                if cost + 0.02 < 1:
                    options.append((cost, yes, no, yp, np))
            if options:
                _, yes, no, yp, np = min(options)
                legs = (
                    Leg(yes, "yes", yp, float(markets[yes]["result"] == "yes")),
                    Leg(no, "no", np, float(markets[no]["result"] == "no")),
                )
                orders.append(
                    Order(
                        "duplicate_payoff",
                        key,
                        ts,
                        max(timestamp(markets[t]["settlement_ts"]) for t in (a, b)),
                        legs,
                    )
                )
                break
    results = []
    trades = []
    for slip in (0, 0.01, 0.02):
        stats, rows = simulate(orders, slippage=slip)
        stats.update(strategy="duplicate_payoff", split="all_exploratory", slippage_per_leg=slip)
        results.append(stats)
        if slip == 0:
            trades = [dict(r, split="all_exploratory") for r in rows]
    manifest = {
        "scope": "Exact-final-definition, quote-coverage-selected duplicate diagnostic; no rule-version or executable-fill proof",
        "coverage": dict(coverage),
        "selected_pairs": len(selected),
        "same_returned_ticker_pairs": alias_pairs,
        "pair_hour_checks": checks,
        "apparent_before_fees": len(apparent),
        "qualifying_signals": len(orders),
        "raw_sha256": sorted(set(raw_hashes)),
        "caveats": [
            "Both-leg lifetime volume is a retrospective data-coverage filter, not a trading signal",
            "Hourly closes may be asynchronous or stale",
            "Generic fee model and no depth",
            "Equal final rules do not establish equality of historical rule versions",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("selected_pairs", selected),
        ("results", results),
        ("trades", trades),
        ("apparent_anomalies", apparent),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    main(allow_fetch=parser.parse_args().fetch)
