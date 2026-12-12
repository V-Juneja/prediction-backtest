"""Bounded NAM/GFS issuance variants; runtime is not original delivery time."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import requests

from pp.data.http import PoliteClient
from pp.data.store import RawStore

URL = "https://mesonet.agron.iastate.edu/api/1/mos.json"


def main():
    store = RawStore()
    targets = sorted({m["target_date"] for _, m in store.iter_records("iem")})
    cached = set()
    for _, meta in store.iter_records("iem_forecast_variants"):
        cached.add((meta["target_date"], meta["variant"]))
    client = PoliteClient(min_interval=0.6)
    requested = 0
    empty = []
    for target in targets:
        day = datetime.fromisoformat(target).replace(tzinfo=UTC)
        variants = [
            ("nam_prior12", "NAM", day - timedelta(hours=12)),
            ("gfs_current00", "GFS", day),
        ]
        for variant, model, run in variants:
            if (target, variant) in cached:
                continue
            if requested >= 350:
                raise RuntimeError("350-request run cap; rerun to resume")
            params = {"station": "KNYC", "model": model, "runtime": run.strftime("%Y-%m-%d %H:%MZ")}
            status = 200
            try:
                response = client.get(URL, params=params)
                doc = response.json()
                if not isinstance(doc.get("data"), list):
                    raise TypeError("Missing forecast data")
            except requests.HTTPError as exc:
                if exc.response is None or exc.response.status_code != 404:
                    raise
                response = exc.response
                doc = {"data": []}
                status = 404
            store.write_raw(
                "iem_forecast_variants",
                "mos-" + uuid4().hex,
                response.content,
                {
                    "url": URL,
                    "params": params,
                    "target_date": target,
                    "variant": variant,
                    "http_status": status,
                    "availability": "Model initialization time only; original publication not independently verified",
                },
            )
            requested += 1
            if not doc["data"]:
                empty.append([target, variant])
            print(requested, target, variant, len(doc["data"]), flush=True)
    empty = []
    for payload, meta in store.iter_records("iem_forecast_variants"):
        if meta.get("http_status", 200) != 200 or not json.loads(payload).get("data"):
            empty.append([meta["target_date"], meta["variant"], meta.get("http_status", 200)])
    out = Path("reports/kalshi/intraday_weather_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "forecast_variant_collection.json").write_text(
        json.dumps(
            {
                "targets": len(targets),
                "new_requests": requested,
                "empty_runs": empty,
                "scope": "NAM prior-day 12Z and GFS target-day 00Z, KNYC; capped and cached",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
