"""Minute confirmation of selected apparent duplicate-payoff price gaps.

Counts quote observations, not independent trades or actual fills.
"""

import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from pp.research.replay import fee


def main():
    candidates = json.loads(
        Path("reports/kalshi/duplicate_payoff_replay_v1/apparent_anomalies.json").read_text()
    )
    store = RawStore()
    source = "kalshi_duplicate_minute"
    cache = {}
    for payload, meta in store.iter_records(source):
        cache[(meta["ticker"], meta["hour_end"])] = json.loads(payload)
    client = PoliteClient(min_interval=0.3)
    rows = []
    for candidate in candidates:
        end = candidate["ts"]
        books = []
        for t in (candidate["yes"], candidate["no"]):
            key = (t, end)
            if key not in cache:
                url = BASE + f"/historical/markets/{t}/candlesticks"
                params = {"start_ts": end - 3600, "end_ts": end, "period_interval": 1}
                r = client.get(url, params=params)
                doc = r.json()
                if not isinstance(doc.get("candlesticks"), list):
                    raise TypeError("Missing candles")
                store.write_raw(
                    source,
                    "candles-" + uuid4().hex,
                    r.content,
                    {"url": url, "params": params, "ticker": t, "hour_end": end},
                )
                cache[key] = doc
            books.append({b["end_period_ts"]: b for b in cache[key]["candlesticks"]})
        common = sorted(set(books[0]) & set(books[1]))
        checks = both_volume = positive100 = positive1 = buffered = 0
        examples = []
        for ts in common:
            a, b = books[0][ts], books[1][ts]
            try:
                abid = float(a["yes_bid"]["close"])
                aask = float(a["yes_ask"]["close"])
                bbid = float(b["yes_bid"]["close"])
                bask = float(b["yes_ask"]["close"])
                if not (
                    0 < abid <= aask < 1
                    and 0 < bbid <= bask < 1
                    and aask - abid <= 0.05
                    and bask - bbid <= 0.05
                ):
                    continue
                checks += 1
                both = float(a.get("volume") or 0) > 0 and float(b.get("volume") or 0) > 0
                both_volume += int(both)
                yes, no = aask, 1 - bbid
                cost100 = yes + no + fee(yes, 100) + fee(no, 100)
                cost1 = yes + no + fee(yes, 1) + fee(no, 1)
                positive100 += int(cost100 < 1 - 1e-9)
                positive1 += int(cost1 < 1 - 1e-9)
                buffered += int(cost100 + 0.02 < 1 - 1e-9)
                if cost100 < 1 - 1e-9:
                    examples.append(
                        {
                            "ts": ts,
                            "cost_per_pair_100_units": cost100,
                            "cost_per_pair_1_unit": cost1,
                            "both_minute_volumes_positive": bool(both),
                        }
                    )
            except (TypeError, ValueError, KeyError):
                continue
        rows.append(
            {
                "yes": candidate["yes"],
                "no": candidate["no"],
                "hour_end": end,
                "valid_quote_minutes": checks,
                "both_volume_minutes": both_volume,
                "positive_after_fees_100_unit_minutes": positive100,
                "positive_after_fees_1_unit_minutes": positive1,
                "positive_with_1_cent_per_leg_buffer": buffered,
                "examples": examples,
            }
        )
    result = {
        "scope": "Selected hourly-gap minute audit; no order size, simultaneity or fill proof; observations are not independent trades",
        "candidate_hours": len(rows),
        "rows": rows,
    }
    Path("reports/kalshi/duplicate_minute_audit.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
