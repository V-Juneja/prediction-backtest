"""Strict raw hourly bid/ask inputs for quote-based research adapters."""

import json
from collections import defaultdict

from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp


def load(source, markets):
    quotes, hashes = defaultdict(dict), []
    invalid = defaultdict(int)
    for payload, meta in RawStore().iter_records(source):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        if meta["params"]["period_interval"] != 60:
            raise ValueError("Hourly query required")
        ticker = meta["ticker"]
        market = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = bar["end_period_ts"]
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    isinstance(ts, int)
                    and not isinstance(ts, bool)
                    and 0 < bid <= ask < 1
                    and ask - bid <= 0.050000001
                    and volume > 0
                    and timestamp(market["open_time"])
                    <= ts
                    < min(timestamp(market["close_time"]), timestamp(market["settlement_ts"]))
                    and meta["params"]["start_ts"] <= ts <= meta["params"]["end_ts"]
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                if ts in quotes[ticker] and quotes[ticker][ts] != (bid, ask):
                    raise RuntimeError("Conflicting raw quote")
                quotes[ticker][ts] = bid, ask
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)
