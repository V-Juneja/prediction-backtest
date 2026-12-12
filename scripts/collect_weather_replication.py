"""Bounded, resumable inputs for the frozen October–December replication."""

import csv
import hashlib
import io
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import requests

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

SOURCE = "weather_replication_2026_oct_dec"
START = datetime(2026, 10, 7, tzinfo=UTC)
END = datetime(2026, 12, 5, tzinfo=UTC)


def main():
    manifest = json.loads(
        Path("experiments/specs/weather_replication_2026_oct_dec_v1.dependencies.json").read_text()
    )
    for path, expected in {
        **manifest["plan_sha256"],
        **manifest["strategy_dependency_sha256"],
    }.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen dependency changed: {path}")
    store = RawStore()
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): (p, m)
        for p, m in store.iter_records(SOURCE)
    }
    client = PoliteClient(min_interval=0.4)
    count = 0

    def fetch(url, params=None, **meta):
        nonlocal count
        params = params or {}
        key = (url, json.dumps(params, sort_keys=True))
        if key in cache:
            return cache[key]
        if count >= 1100 or shutil.disk_usage(".").free < 24 * 1024**3:
            raise RuntimeError("Bounded collection stopped; rerun to resume")
        status = 200
        try:
            response = client.get(url, params=params)
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code != 404:
                raise
            response, status = exc.response, 404
        metadata = dict(url=url, params=params, http_status=status, **meta)
        store.write_raw(SOURCE, "response-" + uuid4().hex, response.content, metadata)
        cache[key] = response.content, metadata
        count += 1
        if count % 20 == 0:
            print(count, "new requests", meta, flush=True)
        return cache[key]

    payload, _ = fetch(BASE + "/historical/cutoff", kind="cutoff")
    print("Cutoff:", payload.decode(), flush=True)
    markets = {}
    for series in ("KXHIGHNY", "KXLOWTNYC"):
        cursor = ""
        for page in range(10):
            params = {"series_ticker": series, "status": "settled", "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            payload, meta = fetch(BASE + "/markets", params, kind="markets", series=series)
            doc = json.loads(payload)
            if not isinstance(doc.get("markets"), list):
                raise TypeError("Missing markets")
            for market in doc["markets"]:
                try:
                    day = datetime.strptime(market["event_ticker"].split("-")[1], "%y%b%d").replace(
                        tzinfo=UTC
                    )
                except (ValueError, KeyError, IndexError):
                    continue
                if START <= day <= END:
                    markets[market["ticker"]] = (market, day)
            cursor = doc.get("cursor")
            print(series, page, len(doc["markets"]), "selected total", len(markets), flush=True)
            if not cursor:
                break
        else:
            raise RuntimeError("Catalog page cap; coverage incomplete")
    for ticker, (market, day) in sorted(markets.items()):
        params = {
            "start_ts": int((day + timedelta(hours=6)).timestamp()),
            "end_ts": int((day + timedelta(hours=14)).timestamp()),
            "period_interval": 60,
        }
        url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
        payload, meta = fetch(
            url, params, ticker=ticker, kind="candles", target_date=day.date().isoformat()
        )
        if meta["http_status"] != 200 or not isinstance(
            json.loads(payload).get("candlesticks"), list
        ):
            raise ValueError(f"Unavailable current candles: {ticker}")
    day = START
    while day <= END:
        for variant, runtime in [
            ("gfs_prior12", day - timedelta(hours=12)),
            ("gfs_current00", day),
        ]:
            fetch(
                "https://mesonet.agron.iastate.edu/api/1/mos.json",
                {"station": "KNYC", "model": "GFS", "runtime": runtime.strftime("%Y-%m-%d %H:%MZ")},
                kind="forecast",
                variant=variant,
                target_date=day.date().isoformat(),
                availability="Runtime only; original delivery unverified",
            )
        day += timedelta(days=1)
    params = {
        "station": "NYC",
        "data": ["tmpf", "dwpf", "sknt", "drct", "p01i"],
        "year1": 2026,
        "month1": 10,
        "day1": 6,
        "year2": 2026,
        "month2": 12,
        "day2": 7,
        "tz": "Etc/UTC",
        "format": "onlycomma",
        "latlon": "no",
        "elev": "no",
        "missing": "M",
        "trace": "T",
        "direct": "no",
        "report_type": ["3", "4"],
    }
    payload, _ = fetch(
        "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py",
        params,
        kind="observations",
        availability="Observation-valid time; original delivery unverified",
    )
    observation_rows = list(csv.DictReader(io.StringIO(payload.decode())))
    if not observation_rows or not {"station", "valid", "tmpf"} <= set(observation_rows[0]):
        raise ValueError("Invalid observation CSV")
    missing_runs = []
    for payload, meta in cache.values():
        if meta.get("kind") == "forecast" and (
            meta.get("http_status", 200) != 200 or not json.loads(payload).get("data")
        ):
            missing_runs.append(
                [meta["target_date"], meta["variant"], meta.get("http_status", 200)]
            )
    coverage = {
        series: sorted(
            {
                day.date().isoformat()
                for ticker, (_, day) in markets.items()
                if ticker.startswith(series + "-")
            }
        )
        for series in ("KXHIGHNY", "KXLOWTNYC")
    }
    out = Path("reports/kalshi/weather_replication_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "collection.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "new_requests": count,
                "contracts": len(markets),
                "dates": coverage,
                "expected_days": 60,
                "missing_forecast_runs": missing_runs,
                "observation_rows": len(observation_rows),
                "cached_responses": len(cache),
                "selection": "All listed brackets, fixed 06–14 UTC windows; no outcome selection",
            },
            indent=2,
        )
    )
    print("Complete:", len(markets), "contracts", count, "new requests", flush=True)


if __name__ == "__main__":
    main()
