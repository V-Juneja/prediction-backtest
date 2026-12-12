"""Cash-funded fixed first-quote replay of official availability updates."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_nba_injury_candles import SOURCE
from scripts.extract_nba_injury_reports import OUT
from scripts.kalshi_hourly_quote_inputs import load

SPEC = Path("experiments/specs/nba_injury_v1.json")


def main():
    spec = json.loads(SPEC.read_text())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    forecasts = json.loads((OUT / "forecasts.json").read_text())["forecasts"]
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != len(audit["admitted"]) or collection["contract_audit_sha256"] != hashlib.sha256((OUT / "contract_audit.json").read_bytes()).hexdigest():
        raise ValueError("Incomplete or changed entry cohort")
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_nba_injury_catalog_v1"):
        hashes.append(meta["sha256"])
        markets.update({m["ticker"]: m for m in json.loads(payload)["markets"]})
    quotes, qhashes, quality = load(SOURCE, markets)
    parameters = {(r["game_id"], r["model"]): r for r in forecasts}
    models = ("availability_updated", "earlier_report_control")
    predictions, orders, diagnostics, later = [], defaultdict(list), Counter(), set()
    for game in audit["admitted"]:
        ticker, event = game["ticker"], game["event"]
        decision, start = (int(pd.Timestamp(game[k]).timestamp()) for k in ("decision", "start"))
        if int(game["report_day"][-2:]) >= 16:
            later.add(event)
        times = sorted(ts for ts in quotes.get(ticker, {}) if decision + 3600 <= ts < start)
        if not times:
            diagnostics["no_entry_quote"] += 1
            continue
        entry = times[0]
        bid, ask = quotes[ticker][entry]
        for model in models:
            forecast = parameters[game["game_id"], model]
            if pd.Timestamp(forecast["decision"]).timestamp() != decision:
                raise ValueError("Forecast decision mismatch")
            p = forecast["home_probability"]
            predictions.append({"model": model, "event": event, "ticker": ticker, "game_id": game["game_id"], "decision": decision, "entry": entry, "p": p, "bid": bid, "ask": ask, "outcome": game["settlement_value"]})
            options = [(winp - price - fee(price), side, price, winp) for side, price, winp in (("yes", ask, p), ("no", 1 - bid, 1 - p))]
            edge, side, price, winp = max(options)
            if edge >= 0.05:
                payout = game["settlement_value"] if side == "yes" else 1 - game["settlement_value"]
                orders[model].append(Order(model, event, entry, int(pd.Timestamp(game["settlement_ts"]).timestamp()), (Leg(ticker, side, price, payout),), forecast_win_probability=winp))
    results, trades = [], []
    for model in models:
        for split in ("development", "later_evaluation"):
            selected = [o for o in orders[model] if (o.event in later) == (split == "later_evaluation")]
            for slip in spec["slippage_per_entry"]:
                stats, exported = simulate(selected, bankroll=spec["bankroll"], event_cap=spec["event_cash_cap"], contracts=spec["max_contracts"], slippage=slip)
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(row, split=split) for row in exported)
    hashes.extend(meta["sha256"] for source in ("nba_injury_reports_v1", "nba_injury_calibration_v1", "local_nba_injury_inputs_v1", "kalshi_nba_injury_terms_v1") for _, meta in RawStore().iter_records(source))
    paths = [SPEC, OUT / "forecasts.json", OUT / "contract_audit.json", OUT / "calibration_inputs.json", OUT / "player_strengths.json"]
    manifest = {"original_ids": [58], "scope": spec["scope"], "spec": spec, "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(), "events": len(audit["admitted"]), "contracts": len(audit["admitted"]), "later_event_ids": sorted(later), "diagnostics": dict(diagnostics), "quote_quality": quality, "input_sha256": sorted(set(hashes + qhashes)), "supporting_file_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}}
    for name, value in (("manifest", manifest), ("results", results), ("trades", trades), ("predictions", predictions)):
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps([{k: r[k] for k in ("model", "split", "slippage", "trades", "net")} for r in results]))


if __name__ == "__main__":
    main()
