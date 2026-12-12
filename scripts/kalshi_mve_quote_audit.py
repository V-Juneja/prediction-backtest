"""Check whether selected AND-combo histories contain usable purchase quotes.

Trade prints and candle lows are never substituted for executable asks.
"""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp


def eligible_quote(m, b):
    try:
        bid = float(b["yes_bid"]["close"])
        ask = float(b["yes_ask"]["close"])
        ts = b["end_period_ts"]
        return (
            timestamp(m["open_time"])
            <= ts
            < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
            and 0 < bid <= ask < 1
            and ask - bid <= 0.05
            and float(b.get("volume") or 0) > 0
        )
    except (TypeError, ValueError, KeyError):
        return False


def main():
    source = Path("reports/kalshi/mve_subset_candidates.json")
    candidates = json.loads(source.read_text())["candidates"]
    store = RawStore()
    cache = {}
    hashes = []
    for payload, meta in store.iter_records("kalshi_mve_subset"):
        cache[meta["ticker"]] = json.loads(payload)
        hashes.append(meta["sha256"])
    client = PoliteClient(min_interval=0.3)
    rows = []
    for candidate in candidates:
        m = candidate["metadata"]
        t = m["ticker"]
        if (
            hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()
            != candidate["payload_sha256"]
        ):
            raise ValueError("Catalog metadata hash mismatch")
        if t not in cache:
            url = BASE + f"/historical/markets/{t}/candlesticks"
            params = {
                "start_ts": timestamp(m["open_time"]) - 60,
                "end_ts": timestamp(m["close_time"]),
                "period_interval": 1,
            }
            if params["end_ts"] - params["start_ts"] > 4999 * 60:
                raise ValueError("Candidate lifetime exceeds bounded audit")
            r = client.get(url, params=params)
            doc = r.json()
            if not isinstance(doc.get("candlesticks"), list):
                raise TypeError("Missing candles")
            store.write_raw(
                "kalshi_mve_subset",
                "candles-" + uuid4().hex,
                r.content,
                {"url": url, "params": params, "ticker": t},
            )
            cache[t] = doc
            hashes.append(hashlib.sha256(r.content).hexdigest())
        good = 0
        prints = 0
        boundaries = 0
        for b in cache[t]["candlesticks"]:
            try:
                bid = float(b["yes_bid"]["close"])
                ask = float(b["yes_ask"]["close"])
                volume = float(b.get("volume") or 0)
                if volume > 0:
                    prints += 1
                if bid == 0 or ask == 1:
                    boundaries += 1
                good += int(eligible_quote(m, b))
            except (TypeError, ValueError, KeyError):
                continue
        rows.append(
            {
                "ticker": t,
                "candles": len(cache[t]["candlesticks"]),
                "minutes_with_trade_volume": prints,
                "boundary_quote_minutes": boundaries,
                "eligible_quote_minutes": good,
            }
        )
    result = {
        "scope": "Selected 20 AND-combo parents only; subset arbitrage remains unpriced without executable parent/leg histories",
        "candidate_file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "raw_sha256": sorted(set(hashes)),
        "parents": len(rows),
        "eligible_parent_minutes": sum(r["eligible_quote_minutes"] for r in rows),
        "rows": rows,
        "conclusion": "No trade-price or candle-low fill assumptions; zero eligible parent minutes prevents a supported subset-arbitrage backtest"
        if not any(r["eligible_quote_minutes"] for r in rows)
        else "Further constituent quote collection required",
    }
    out = Path("reports/kalshi/mve_quote_audit.json")
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("parents", "eligible_parent_minutes", "conclusion")}))


if __name__ == "__main__":
    main()
