"""Strict raw one-minute bid/ask inputs for the registered pregame prop window."""

import json
from collections import Counter, defaultdict

import pandas as pd

from pp.data.store import RawStore


def load(source, markets):
    quotes, hashes, invalid = defaultdict(dict), [], Counter()
    for payload, meta in RawStore().iter_records(source):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        if meta["params"]["period_interval"] != 1:
            raise ValueError("Registered one-minute query required")
        ticker, params = meta["ticker"], meta["params"]
        market = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                time = bar["end_period_ts"]
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (isinstance(time, int) and not isinstance(time, bool) and time % 60 == 0 and 0 < bid <= ask < 1 and ask - bid <= 0.050000001 and volume > 0 and int(pd.Timestamp(market["open_time"]).timestamp()) <= time < min(int(pd.Timestamp(market["close_time"]).timestamp()), int(pd.Timestamp(market["settlement_ts"]).timestamp())) and params["start_ts"] <= time <= params["end_ts"]):
                    invalid["ineligible_quote"] += 1
                    continue
                if time in quotes[ticker] and quotes[ticker][time] != (bid, ask):
                    raise RuntimeError("Conflicting raw minute quote")
                quotes[ticker][time] = bid, ask
            except (KeyError, TypeError, ValueError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)
