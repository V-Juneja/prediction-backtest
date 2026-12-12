"""Chronological NBA rest/travel and injury-impact forecast screens.

Original #62 and pregame proxy for #59; monthly models fit resolved older games.
Local source features are reconstructed, not originally timestamped predictions.
"""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, timestamp

OUT = Path("reports/kalshi/nba_model_replay_v1")
ALIASES = {"NYK": "NY", "SAS": "SA", "GSW": "GS", "NOP": "NO", "UTA": "UTAH", "WAS": "WSH"}
GROUPS = {
    "elo_baseline": ["elo_logit"],
    "rest_travel": [
        "elo_logit",
        "rest_diff",
        "travel_miles_diff",
        "timezone_shift_diff",
        "games_last4_diff",
        "games_last7_diff",
    ],
    "injury_impact": ["elo_logit", "availability_impact_diff", "report_snapshot_available"],
    "combined": [
        "elo_logit",
        "rest_diff",
        "travel_miles_diff",
        "timezone_shift_diff",
        "games_last4_diff",
        "games_last7_diff",
        "availability_impact_diff",
        "report_snapshot_available",
    ],
}


def asof_availability(frame):
    d = frame.copy()
    stamp = pd.to_datetime(d.report_snapshot_utc, utc=True, errors="coerce")
    usable = stamp.notna() & (stamp < d.decision)
    d.loc[~usable, "availability_impact_diff"] = np.nan
    d.loc[~usable, "report_snapshot_available"] = 0
    return d


def feature_table(path="data/derived/nba_research/pregame_with_2026_playoffs.csv"):
    path = Path(path)
    d = pd.read_csv(path, dtype={"game_id": str})
    d["date"] = pd.to_datetime(d.date, utc=True)
    injuries = Path("/Users/vj/sports-analysis/data/nba_point_in_time_availability_features.csv")
    av = pd.read_csv(injuries, dtype={"game_id": str})[
        ["game_id", "availability_impact_diff", "report_snapshot_available", "report_snapshot_utc"]
    ]
    d = d.merge(av, on="game_id", how="left", validate="one_to_one")
    d["decision"] = d.date - pd.Timedelta(hours=2)
    d = asof_availability(d)
    d["elo_logit"] = logit(d.elo_probability.clip(1e-6, 1 - 1e-6))
    d["local_date"] = d.date.dt.tz_convert("America/New_York").dt.strftime("%y%b%d").str.upper()
    return d, {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (path, injuries)}


def archive(sources=("kalshi", "kalshi_sports_extension")):
    markets = {}
    quotes = defaultdict(dict)
    hashes = set()
    for source in sources:
        for payload, meta in RawStore().iter_records(source):
            d = json.loads(payload)
            hashes.add(meta["sha256"])
            if meta["url"].endswith("/historical/markets"):
                for m in d.get("markets", []):
                    if m.get("ticker", "").startswith("KXNBAGAME-"):
                        markets[m["ticker"]] = m
            elif "/candlesticks" in meta["url"]:
                t = d.get("ticker") or meta.get("ticker")
                if t and t.startswith("KXNBAGAME-"):
                    for b in d.get("candlesticks", []):
                        quotes[t][b["end_period_ts"]] = b
    return markets, quotes, sorted(hashes)


def matched_games(d, markets, quotes):
    lookup = {}
    reverse = {v: k for k, v in ALIASES.items()}
    for r in d.itertuples():
        key = (
            r.local_date
            + reverse.get(r.away_team, r.away_team)
            + reverse.get(r.home_team, r.home_team)
        )
        lookup[key] = r.Index
    candidates = {}
    failures = defaultdict(int)
    for t, m in sorted(markets.items()):
        event = m.get("event_ticker", "")
        suffix = event.removeprefix("KXNBAGAME-")
        if suffix not in lookup:
            failures["no_local_game_match"] += 1
            continue
        row = d.loc[lookup[suffix]]
        team = ALIASES.get(t.rsplit("-", 1)[-1], t.rsplit("-", 1)[-1])
        if team not in (row.home_team, row.away_team):
            failures["unknown_selected_team"] += 1
            continue
        y = int(row.home_win) if team == row.home_team else 1 - int(row.home_win)
        if m.get("result") not in ("yes", "no") or y != int(m["result"] == "yes"):
            failures["outcome_disagrees"] += 1
            continue
        decision = int(row.decision.timestamp())
        tipoff = int(row.date.timestamp())
        valid = []
        for ts, b in quotes[t].items():
            try:
                bid = float(b["yes_bid"]["close"])
                ask = float(b["yes_ask"]["close"])
                if not decision + 60 <= ts <= decision + 3600 or ts >= tipoff - 900:
                    continue
                if not 0 < bid <= ask < 1 or ask - bid > 0.05 or float(b.get("volume") or 0) <= 0:
                    continue
                if ts >= min(timestamp(m["close_time"]), timestamp(m["settlement_ts"])):
                    continue
                valid.append((ts, bid, ask))
            except (KeyError, TypeError, ValueError):
                continue
        if not valid:
            failures["no_entry_quote"] += 1
            continue
        ts, bid, ask = min(valid)
        # One ticker per event chosen by ticker order, independent of forecasts/outcome.
        candidates.setdefault(
            event,
            {
                "event": event,
                "ticker": t,
                "index": lookup[suffix],
                "home_yes": team == row.home_team,
                "entry": ts,
                "bid": bid,
                "ask": ask,
                "resolved": timestamp(m["settlement_ts"]),
                "outcome": y,
            },
        )
    return sorted(candidates.values(), key=lambda r: r["entry"]), dict(failures)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    d, feature_hashes = feature_table()
    markets, quotes, hashes = archive()
    matches, failures = matched_games(d, markets, quotes)
    cache = {}
    predictions = []
    orders = defaultdict(list)
    later = {r["event"] for r in matches[int(0.7 * len(matches)) :]}
    for r in matches:
        row = d.loc[r["index"]]
        month = row.decision.normalize().replace(day=1)
        train = d[
            (d.date + pd.Timedelta(days=1) < month)
            & (d.date >= pd.Timestamp("2015-01-01", tz="UTC"))
        ]
        if len(train) < 1000:
            continue
        for model, cols in GROUPS.items():
            key = (month.isoformat(), model)
            if key not in cache:
                fit = make_pipeline(
                    SimpleImputer(strategy="constant", fill_value=0),
                    StandardScaler(),
                    LogisticRegression(C=1.0, max_iter=1000),
                )
                fit.fit(train[cols], train.home_win)
                cache[key] = fit
            p = float(cache[key].predict_proba(d.loc[[r["index"]], cols])[0, 1])
            if not r["home_yes"]:
                p = 1 - p
            predictions.append(
                dict(
                    r,
                    model=model,
                    p=p,
                    training_rows=len(train),
                    train_cutoff=month.isoformat(),
                    decision=row.decision.isoformat(),
                    report_snapshot=str(row.report_snapshot_utc),
                    availability_used=bool(row.report_snapshot_available == 1),
                )
            )
            options = [
                (p - r["ask"] - fee(r["ask"]), "yes", r["ask"]),
                ((1 - p) - (1 - r["bid"]) - fee(1 - r["bid"]), "no", 1 - r["bid"]),
            ]
            edge, side, price = max(options)
            if edge >= 0.05:
                orders[model].append(
                    Order(
                        model,
                        r["event"],
                        r["entry"],
                        r["resolved"],
                        (Leg(r["ticker"], side, price, float(r["outcome"] == (side == "yes"))),),
                    )
                )
    results = []
    trades = []
    for model in GROUPS:
        for split in ("development", "later_evaluation"):
            selected = [
                r for r in orders[model] if (r.event in later) == (split == "later_evaluation")
            ]
            for slip in (0, 0.01, 0.02):
                stats, rows = simulate(selected, slippage=slip)
                stats.update(
                    model=model, split=split, slippage=slip, event_roi_ci_unadjusted=bootstrap(rows)
                )
                results.append(stats)
                if slip == 0:
                    trades.extend(dict(row, split=split) for row in rows)
    manifest = {
        "scope": "Exploratory reconstructed pregame models; hypothetical candle fills, not audited executable orders",
        "matched_games": len(matches),
        "failures": failures,
        "feature_columns": GROUPS,
        "feature_hashes": feature_hashes,
        "raw_hashes": hashes,
        "later_events": len(later),
        "minimum_training_rows": 1000,
        "caveats": [
            "Generic fees, no depth or quote freshness guarantee",
            "Regular-season and playoff mixture",
            "Injury model uses reconstructed prior-game impact features, not an event-driven status-change strategy",
            "Later sample reused; small test event counts do not validate profitability",
        ],
    }
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                "matched_games": len(matches),
                "failures": failures,
                "results": [r for r in results if r["slippage"] == 0],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
