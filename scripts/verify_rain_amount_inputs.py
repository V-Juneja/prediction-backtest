"""Independent raw coverage, forecast-field and training-availability checks."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pp.data.store import RawStore
from scripts.audit_rain_amount_inputs import OUT


def ts(value):
    d = datetime.fromisoformat(value)
    return int((d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)).timestamp())


def main():
    data = json.loads((OUT / "forecast_features.json").read_text())
    days = {r["target"]: r for r in data["days"]}
    forecast_days = set()
    for payload, meta in RawStore().iter_records("iem_rain_amount_v1"):
        day = days[meta["target_date"]]
        if meta.get("http_status", 200) != 200:
            continue
        start = datetime.fromisoformat(day["target"]).replace(tzinfo=UTC)
        required = [int((start + timedelta(hours=h)).timestamp()) for h in (6, 12, 18, 24, 30)]
        fields = {}
        for row in json.loads(payload)["data"]:
            if (
                row.get("station") != "KNYC"
                or row.get("model") != "GFS"
                or ts(row["runtime_utc"]) != day["runtime"]
            ):
                continue
            valid = ts(row["ftime_utc"])
            if valid in required and row.get("q06") is not None and row.get("p06") is not None:
                fields[valid] = float(row["q06"]), float(row["p06"]) / 100
        if set(fields) != set(required):
            if day["features"] is not None:
                raise ValueError("Missing raw forecast period was filled")
            continue
        vector = [fields[t][0] for t in required] + [fields[t][1] for t in required]
        if vector != day["features"] or day["runtime"] + 21600 > day["decision"]:
            raise ValueError("Forecast field/runtime mismatch")
        forecast_days.add(day["target"])
    expected = {
        (c["ticker"], d["decision"], d["decision"] + 7200): d
        for d in days.values()
        for c in d["contracts"]
    }
    seen, eligible, exact = set(), 0, 0
    for payload, meta in RawStore().iter_records("kalshi_rain_amount_candles_v1"):
        if meta.get("kind") != "candles":
            continue
        key = meta["ticker"], meta["params"]["start_ts"], meta["params"]["end_ts"]
        if key not in expected or meta["params"]["period_interval"] != 60:
            raise ValueError("Quote query differs from registered cohort/window")
        seen.add(key)
        for bar in json.loads(payload)["candlesticks"]:
            if bar["end_period_ts"] != expected[key]["decision"] + 3600:
                continue
            exact += 1
            try:
                bid = Decimal(str(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close"))))
                ask = Decimal(str(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close"))))
                volume = Decimal(str(bar.get("volume_fp", bar.get("volume")) or 0))
                eligible += int(0 < bid <= ask < 1 and ask - bid <= Decimal(".05") and volume > 0)
            except (ValueError, TypeError, ArithmeticError):
                continue
    if seen != set(expected):
        raise ValueError("Incomplete quote requests")
    checks = 0
    for r in json.loads((OUT / "forecast_assessments.json").read_text()):
        day = days[r["target"]]
        for target in r["selected_training_dates"]:
            prior = days[target]
            if target >= day["target"] or prior["resolved"] >= day["decision"]:
                raise ValueError("Unavailable training outcome")
            checks += 1
    if eligible != 0:
        raise ValueError("Unexpected eligible quote: update trading-coverage status and rerun")
    result = {
        "status": "passed",
        "raw_feature_dates_checked": len(forecast_days),
        "quote_requests_checked": len(seen),
        "exact_entry_bars": exact,
        "eligible_exact_entry_quotes": eligible,
        "training_date_checks": checks,
        "scope": "Input consistency and absence of eligible entries, not validation of profit or original source receipt timing",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
