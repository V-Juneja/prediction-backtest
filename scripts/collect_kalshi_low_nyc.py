"""NYC low-temperature sample: one forecast-selected bracket per available day.

Choice uses the archived prior-day GFS forecast and explicit bracket bounds,
never the settlement outcome. Quote collection is bounded and resumable.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_weather_consistency import bounds


def main():
    store = RawStore()
    source = "kalshi_low_nyc"
    markets = {}
    cached = set()
    forecasts = {}
    for payload, meta in store.iter_records("iem"):
        forecasts[meta["target_date"]] = json.loads(payload)["data"]
    for payload, meta in store.iter_records(source):
        doc = json.loads(payload)
        if meta["url"].endswith("/historical/markets"):
            markets.update({m["ticker"]: m for m in doc["markets"]})
        elif "/candlesticks" in meta["url"]:
            cached.add(meta["ticker"])
    client = PoliteClient(min_interval=0.3)
    if not markets:
        params = {"series_ticker": "KXLOWNY", "limit": 1000}
        url = BASE + "/historical/markets"
        r = client.get(url, params=params)
        doc = r.json()
        if not isinstance(doc.get("markets"), list):
            raise TypeError("Missing markets")
        store.write_raw(source, "markets-" + uuid4().hex, r.content, {"url": url, "params": params})
        markets = {m["ticker"]: m for m in doc["markets"]}
    groups = {}
    for t, m in markets.items():
        groups.setdefault(m["event_ticker"], []).append(t)
    selected = []
    requested = 0
    for event, tickers in sorted(groups.items()):
        try:
            target = datetime.strptime(event.split("-")[1], "%y%b%d").date()
        except (ValueError, IndexError):
            continue
        values = [
            float(f["tmp"])
            for f in forecasts.get(target.isoformat(), [])
            if f.get("tmp") is not None
            and datetime.fromisoformat(f["ftime_utc"])
            .replace(tzinfo=UTC)
            .astimezone(ZoneInfo("America/New_York"))
            .date()
            == target
        ]
        if not values:
            continue
        forecast = min(values)
        choices = []
        for t in sorted(tickers):
            limits = bounds(markets[t].get("rules_primary", ""))
            if limits is None:
                continue
            lo, hi = limits
            center = hi if lo is None else lo if hi is None else (lo + hi) / 2
            choices.append((abs(forecast - center), t))
        if not choices:
            continue
        _, ticker = min(choices)
        m = markets[ticker]
        selected.append(
            {
                "event": event,
                "ticker": ticker,
                "forecast_min": forecast,
                "selection": "closest bracket center to prior-day forecast minimum",
            }
        )
        if ticker not in cached:
            if requested >= 200:
                raise RuntimeError("200-request run cap; rerun to resume")
            url = BASE + f"/historical/markets/{ticker}/candlesticks"
            params = {
                "start_ts": timestamp(m["open_time"]),
                "end_ts": timestamp(m["close_time"]),
                "period_interval": 60,
            }
            if params["end_ts"] - params["start_ts"] > 4999 * 3600:
                raise ValueError("Lifetime exceeds bounded candle request")
            r = client.get(url, params=params)
            doc = r.json()
            if not isinstance(doc.get("candlesticks"), list):
                raise TypeError("Missing candles")
            store.write_raw(
                source,
                "candles-" + uuid4().hex,
                r.content,
                {"url": url, "params": params, "ticker": ticker, "event": event},
            )
            requested += 1
        print(len(selected), ticker, flush=True)
    out = Path("reports/kalshi/intraday_weather_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "low_collection.json").write_text(
        json.dumps(
            {
                "catalog_contracts": len(markets),
                "selected_days": len(selected),
                "new_requests": requested,
                "selected": selected,
                "scope": "One ex-ante forecast-selected bracket per day; first 1000 historical series records only",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
