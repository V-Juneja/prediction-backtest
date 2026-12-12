"""Bounded, resumable minute-candle audit of the top exploratory favorite rule."""

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from pp.research.replay import fee

OUT = Path("reports/kalshi/evidence_suite_v1/favorite_minute_audit.json")


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.25)
    cache = {}
    for payload, meta in store.iter_records("kalshi_favorite_audit"):
        cache[(meta["ticker"], meta["signal_ts"])] = json.loads(payload)
    closed = {}
    for payload, meta in store.iter_records("kalshi"):
        if meta["url"].endswith("/historical/markets"):
            for m in json.loads(payload).get("markets", []):
                if m.get("close_time"):
                    closed[m["ticker"]] = int(datetime.fromisoformat(m["close_time"]).timestamp())
    trades = json.loads(Path("reports/kalshi/evidence_suite_v1/trades.json").read_text())
    chosen = [
        r
        for r in trades
        if r["strategy"] == "favorite98_yes:KXHIGHNY" and r["split"] == "later_evaluation"
    ]
    results = []
    for row in chosen:
        ticker = row["tickers"]
        signal = row["entered"]
        key = (ticker, signal)
        if key not in cache:
            url = BASE + f"/historical/markets/{ticker}/candlesticks"
            params = {"start_ts": signal - 60, "end_ts": signal + 600, "period_interval": 1}
            response = client.get(url, params=params)
            doc = response.json()
            if not isinstance(doc.get("candlesticks"), list):
                raise TypeError("Missing candles")
            store.write_raw(
                "kalshi_favorite_audit",
                f"minute-{uuid4().hex}",
                response.content,
                {"url": url, "params": params, "ticker": ticker, "signal_ts": signal},
            )
            cache[key] = doc
        quotes = []
        for b in cache[key]["candlesticks"]:
            try:
                bid = float(b["yes_bid"]["close"])
                ask = float(b["yes_ask"]["close"])
                ts = b["end_period_ts"]
                if (
                    signal + 60 <= ts <= signal + 300
                    and ts < min(row["exited"], closed.get(ticker, row["exited"]))
                    and 0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and float(b.get("volume") or 0) > 0
                ):
                    quotes.append((ts, ask))
            except (KeyError, ValueError, TypeError):
                continue
        # Audit coverage only. A quote must remain within original band.
        eligible = [(ts, p) for ts, p in quotes if 0.98 <= p < 0.991]
        result = {
            "ticker": ticker,
            "signal_ts": signal,
            "minutes_with_volume_and_quotes": len(quotes),
            "eligible_minutes": len(eligible),
            "settlement_only_result": row["payout"] > 0,
        }
        if eligible:
            ts, p = min(eligible)
            result.update(
                delayed_price=p,
                delay_seconds=ts - signal,
                unit_net=(row["payout"] / row["contracts"]) - p - fee(p),
            )
        results.append(result)
        OUT.write_text(
            json.dumps(
                {
                    "scope": "Selected positive sample; minute bars remain hypothetical quotes, no depth or execution proof",
                    "signals": len(chosen),
                    "audited": len(results),
                    "rows": results,
                },
                indent=2,
            )
        )
        print(f"{len(results)}/{len(chosen)}", flush=True)


if __name__ == "__main__":
    main()
