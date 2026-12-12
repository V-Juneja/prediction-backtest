"""Fixed first-minute replay with side-specific no-play payout lower bounds."""

import hashlib
import json
from collections import Counter, defaultdict

import pandas as pd

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_nba_prop_candles import SOURCE
from scripts.kalshi_nba_prop_model import OUT, SPEC
from scripts.nba_prop_probability import lower_payoffs, tail
from scripts.nba_prop_quotes import load


def main():
    spec = json.loads(SPEC.read_text())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    forecasts = json.loads((OUT / "forecasts.json").read_text())["forecasts"]
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != len(audit["admitted"]) or collection["contract_audit_sha256"] != hashlib.sha256((OUT / "contract_audit.json").read_bytes()).hexdigest():
        raise ValueError("Incomplete or changed point-contract cohort")
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_nba_props_catalog_v1"):
        hashes.append(meta["sha256"])
        markets.update({m["ticker"]: m for m in json.loads(payload)["markets"]})
    quotes, qhashes, quality = load(SOURCE, markets)
    parameters = {(r["game_id"], r["player_id"], r["model"]): r for r in forecasts}
    groups = defaultdict(list)
    for row in audit["admitted"]:
        groups[row["game_id"]].append(row)
    models = ("role_rate_negative_binomial", "historical_points_control")
    orders, predictions, diagnostics, later = defaultdict(list), [], Counter(), set()
    for game_id, contracts in sorted(groups.items()):
        game = contracts[0]
        event = game["event"]
        if any(row["event"] != event for row in contracts):
            raise ValueError("Point contracts for one source game have conflicting event identities")
        if int(game["game_date"][-2:]) >= 16:
            later.add(event)
        decision, start = (int(pd.Timestamp(game[k]).timestamp()) for k in ("decision", "start"))
        times = sorted({time for row in contracts for time in quotes.get(row["ticker"], {}) if decision + 60 <= time < start})
        if not times:
            diagnostics["no_entry_quote_games"] += 1
            continue
        entry = times[0]
        for model in models:
            choices = []
            for contract in contracts:
                ticker = contract["ticker"]
                if entry not in quotes.get(ticker, {}):
                    continue
                forecast = parameters[game_id, contract["player_id"], model]
                if pd.Timestamp(forecast["decision"]).timestamp() != decision:
                    raise ValueError("Point forecast decision mismatch")
                conditional = tail(forecast["conditional_point_mean"], forecast["conditional_fano"], contract["threshold"])
                bounds = lower_payoffs(forecast["playing_probability"], conditional)
                bid, ask = quotes[ticker][entry]
                predictions.append({"model": model, "event": event, "game_id": game_id, "ticker": ticker, "player_id": contract["player_id"], "decision": decision, "entry": entry, "conditional_stat_probability": conditional, "playing_probability": forecast["playing_probability"], "yes_payout_lower_bound": bounds["yes"], "no_payout_lower_bound": bounds["no"], "bid": bid, "ask": ask, "actual_settlement": contract["settlement_value"], "entered_observed": contract["entered_observed"], "actual_points": contract["actual_points"], "threshold": contract["threshold"]})
                for side, price in (("yes", ask), ("no", 1 - bid)):
                    edge = bounds[side] - price - fee(price)
                    if edge >= 0.05:
                        choices.append((edge, ticker, side, price, contract))
            if choices:
                _, ticker, side, price, contract = max(choices, key=lambda c: c[:4])
                q = contract["settlement_value"]
                payout = q if side == "yes" else 1 - q
                # A lower bound on expected scalar payout is not a win probability.
                orders[model].append(Order(model, event, entry, int(pd.Timestamp(contract["settlement_ts"]).timestamp()), (Leg(ticker, side, price, payout),)))
    results, trades = [], []
    for model in models:
        for split in ("development", "later_evaluation"):
            selected = [o for o in orders[model] if (o.event in later) == (split == "later_evaluation")]
            for slip in spec["slippage_per_entry"]:
                stats, exported = simulate(selected, bankroll=spec["bankroll"], event_cap=spec["event_cash_cap"], contracts=spec["max_contracts"], slippage=slip)
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(row, split=split) for row in exported)
    hashes.extend(m["sha256"] for source in ("local_nba_prop_stats_v1", "nba_injury_reports_v1", "nba_injury_calibration_v1", "local_nba_injury_inputs_v1", "kalshi_nba_props_terms_v1") for _, m in RawStore().iter_records(source))
    paths = [SPEC, OUT / "player_selection.json", OUT / "forecasts.json", OUT / "contract_audit.json"]
    manifest = {"original_ids": [67], "scope": spec["scope"], "spec": spec, "events": len(groups), "contracts": len(audit["admitted"]), "later_event_ids": sorted(later), "diagnostics": dict(diagnostics), "quote_quality": quality, "input_sha256": sorted(set(hashes + qhashes)), "supporting_file_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}, "forecast_semantics": "Side-specific scalar payout lower bounds, not complementary probabilities or guaranteed profit"}
    for name, value in (("manifest", manifest), ("results", results), ("trades", trades), ("predictions", predictions)):
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps([{k: r[k] for k in ("model", "split", "slippage", "trades", "net")} for r in results]))


if __name__ == "__main__":
    main()
