"""Fixed first-quote Chicago weather subset, using the frozen cash engine."""

import hashlib
import json
from collections import Counter, defaultdict

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_mlb_weather_candles import SOURCE
from scripts.extract_mlb_weather_inputs import OUT, utc
from scripts.kalshi_hourly_quote_inputs import load
from scripts.kalshi_mlb_weather_model import SPEC


def main():
    spec = json.loads(SPEC.read_text())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    fitted = json.loads((OUT / "forecasts.json").read_text())
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != len(audit["admitted"]):
        raise ValueError("Incomplete fixed entry windows")
    if collection["contract_audit_sha256"] != hashlib.sha256((OUT / "contract_audit.json").read_bytes()).hexdigest():
        raise ValueError("Entry-quote cohort changed")
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_mlb_weather_discovery_v1"):
        hashes.append(meta["sha256"])
        if meta.get("kind") == "markets" and set(meta["params"]) <= {"series_ticker", "limit", "cursor"}:
            markets.update({m["ticker"]: m for m in json.loads(payload)["markets"]})
    quotes, qhashes, quality = load(SOURCE, markets)
    hashes.extend(meta["sha256"] for _, meta in RawStore().iter_records("mlb_weather_inputs_v1"))
    forecasts = {(r["game_pk"], r["model"]): r for r in fitted["forecasts"]}
    models = [r["model"] for r in fitted["models"]]
    orders, predictions, diagnostics = defaultdict(list), [], Counter()
    later = set()
    for game in audit["admitted"]:
        ticker, event = game["ticker"], game["event"]
        decision, start = (int(utc(game[k]).timestamp()) for k in ("decision", "start"))
        if utc(game["start"]).month in spec["later_evaluation_months"]:
            later.add(event)
        times = sorted(ts for ts in quotes.get(ticker, {}) if decision + 3600 <= ts < start)
        if not times:
            diagnostics["no_entry_quote"] += 1
            continue
        entry = times[0]
        bid, ask = quotes[ticker][entry]
        for model in models:
            forecast = forecasts[game["game_pk"], model]
            if utc(forecast["decision"]).timestamp() != decision or utc(forecast["assumed_forecast_available"]).timestamp() > decision:
                raise ValueError("Forecast timing mismatch")
            p = forecast["home_probability"]
            predictions.append({"model": model, "event": event, "ticker": ticker, "decision": decision, "entry": entry, "p": p, "bid": bid, "ask": ask, "outcome": game["settlement_value"], "game_pk": game["game_pk"]})
            choices = [(winp - price - fee(price), side, price, winp) for side, price, winp in (("yes", ask, p), ("no", 1 - bid, 1 - p))]
            edge, side, price, winp = max(choices)
            if edge >= 0.05:
                payout = game["settlement_value"] if side == "yes" else 1 - game["settlement_value"]
                orders[model].append(Order(model, event, entry, int(utc(game["settlement_ts"]).timestamp()), (Leg(ticker, side, price, payout),), forecast_win_probability=winp))
    results, trades = [], []
    for model in models:
        for split in ("development", "later_evaluation"):
            selected = [o for o in orders[model] if (o.event in later) == (split == "later_evaluation")]
            for slip in (0, 0.01, 0.02):
                stats, exported = simulate(selected, bankroll=spec["initial_cash"], event_cap=spec["event_cost_cap"], contracts=spec["max_contracts"], slippage=slip)
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(row, split=split) for row in exported)
    manifest = {"original_ids": [63], "scope": spec["scope"], "spec": spec, "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(), "events": len(audit["admitted"]), "contracts": len(audit["admitted"]), "later_event_ids": sorted(later), "diagnostics": dict(diagnostics), "quote_quality": quality, "input_sha256": sorted(set(hashes + qhashes)), "supporting_file_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (SPEC, OUT / "source_inputs.json", OUT / "forecasts.json", OUT / "contract_audit.json")}}
    for name, value in (("manifest", manifest), ("results", results), ("trades", trades), ("predictions", predictions)):
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
