"""All admitted NYC daily rain contracts and exact missing prior-12Z forecasts."""

import json
import shutil
from datetime import UTC, datetime
from uuid import uuid4

import requests

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_rain_occurrence import (
    FORECASTS,
    OUT,
    QUOTES,
    SPEC,
    catalog,
    issued_forecasts,
    prepare,
    raw_probability,
)


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.4)
    coverage = json.loads((OUT / "catalog_coverage.json").read_text())
    if not all(q["complete"] for q in coverage["queries"]):
        raise ValueError("Incomplete source catalog")
    markets, _ = catalog()
    days, excluded = prepare(markets, json.loads(SPEC.read_text()))
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): p
        for p, m in store.iter_records(QUOTES)
    }
    url = BASE + "/historical/cutoff"
    key = url, "{}"
    if key not in cache:
        response = client.get(url)
        store.write_raw(
            QUOTES,
            "cutoff-" + uuid4().hex,
            response.content,
            {"url": url, "params": {}, "kind": "cutoff"},
        )
        cache[key] = response.content
    cutoff = timestamp(json.loads(cache[key])["market_settled_ts"])
    requested = 0
    for day in days:
        ticker = day["ticker"]
        url = (
            BASE + f"/historical/markets/{ticker}/candlesticks"
            if day["resolved"] < cutoff
            else BASE + f"/series/KXRAIN/markets/{ticker}/candlesticks"
        )
        params = {
            "start_ts": day["entry"] - 3600,
            "end_ts": day["entry"] + 3600,
            "period_interval": 60,
        }
        key = url, json.dumps(params, sort_keys=True)
        if key in cache:
            continue
        if requested >= 400 or shutil.disk_usage(".").free < 24 * 1024**3:
            raise RuntimeError("Bounded request/disk cap")
        response = client.get(url, params=params)
        if not isinstance(response.json().get("candlesticks"), list):
            raise TypeError("Missing candles")
        store.write_raw(
            QUOTES,
            "candles-" + uuid4().hex,
            response.content,
            {
                "url": url,
                "params": params,
                "kind": "candles",
                "ticker": ticker,
                "event": day["event"],
            },
        )
        requested += 1
        if requested % 20 == 0:
            print(requested, "new quote requests", flush=True)
    existing, _ = issued_forecasts()
    known = {m["target_date"] for _, m in store.iter_records(FORECASTS)}
    forecast_requests = 0
    for day in days:
        if (
            raw_probability(day, existing.get(day["target"], [])) is not None
            or day["target"] in known
        ):
            continue
        url = "https://mesonet.agron.iastate.edu/api/1/mos.json"
        params = {
            "station": "KNYC",
            "model": "GFS",
            "runtime": datetime.fromtimestamp(day["runtime"], UTC).strftime("%Y-%m-%d %H:%MZ"),
        }
        status = 200
        try:
            response = client.get(url, params=params)
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code != 404:
                raise
            response, status = exc.response, 404
        store.write_raw(
            FORECASTS,
            "mos-" + uuid4().hex,
            response.content,
            {
                "url": url,
                "params": params,
                "target_date": day["target"],
                "http_status": status,
                "availability": "Runtime only; original receipt not independently verified",
            },
        )
        forecast_requests += 1
    (OUT / "collection.json").write_text(
        json.dumps(
            {
                "complete": True,
                "contracts": len(days),
                "new_quote_requests": requested,
                "new_forecast_requests": forecast_requests,
                "excluded": excluded,
                "selection": "All rule-admitted NYC daily rain dates in registered range; no outcome selection",
            },
            indent=2,
        )
    )
    print(
        "Complete", len(days), "contracts;", forecast_requests, "new forecast requests", flush=True
    )


if __name__ == "__main__":
    main()
