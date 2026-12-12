"""Frozen-rule earlier-season replication of the NBA rest/travel candidate.

Keeps the v1 2026 results intact. Identical feature allow-list, monthly training,
edge threshold, entry timing and costs; 2025 is exploratory, not new holdout.
"""

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap
from scripts.kalshi_nba_model_replay import GROUPS, archive, feature_table, matched_games

OUT = Path("reports/kalshi/nba_replication_v2")


def main():
    d, feature_hashes = feature_table("data/derived/nba_research_v2/pregame_with_playoffs.csv")
    markets, quotes, raw_hashes = archive(("kalshi_sports_extension", "kalshi_nba_replication"))
    allmatches, failures = matched_games(d, markets, quotes)
    matches = [
        r
        for r in allmatches
        if int(d.loc[r["index"], "season"]) == 2025 and d.loc[r["index"], "phase"] == "playoffs"
    ]
    cache = {}
    predictions = []
    orders = defaultdict(list)
    for r in matches:
        row = d.loc[r["index"]]
        month = row.decision.normalize().replace(day=1)
        train = d[
            (d.date + pd.Timedelta(days=1) < month)
            & (d.date >= pd.Timestamp("2015-01-01", tz="UTC"))
        ]
        if len(train) < 1000:
            continue
        for model in ("elo_baseline", "rest_travel"):
            cols = GROUPS[model]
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
                    phase=row.phase,
                    season=int(row.season),
                )
            )
            choices = [
                (p - r["ask"] - fee(r["ask"]), "yes", r["ask"]),
                ((1 - p) - (1 - r["bid"]) - fee(1 - r["bid"]), "no", 1 - r["bid"]),
            ]
            edge, side, price = max(choices)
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
    for model in ("elo_baseline", "rest_travel"):
        for slip in (0, 0.01, 0.02):
            stats, rows = simulate(orders[model], slippage=slip)
            stats.update(
                model=model,
                split="replication_2025",
                slippage=slip,
                event_roi_ci_unadjusted=bootstrap(rows),
            )
            results.append(stats)
            if slip == 0:
                trades.extend(dict(row, split="replication_2025") for row in rows)
    manifest = {
        "scope": "Earlier-season exploratory replication with frozen v1 model/rule settings; not an untouched holdout",
        "target_season": 2025,
        "target_phase": "playoffs",
        "matched_games": len(matches),
        "all_archive_matches": len(allmatches),
        "match_failures_all_archive": failures,
        "feature_hashes": feature_hashes,
        "raw_hashes": raw_hashes,
        "feature_columns": {k: GROUPS[k] for k in ("elo_baseline", "rest_travel")},
        "unchanged_settings": [
            "monthly training cutoff",
            "24h label embargo",
            "2015+ training history",
            "C=1 logistic regression",
            "5-point net-edge threshold",
            "2h pregame decision",
            "60m delayed-quote window",
            "100-unit and $100/event caps",
            "generic fees and 0/1/2-cent slippage",
        ],
        "caveats": [
            "Selection based on schedule/quote coverage, not realized winner",
            "2025 and 2026 use separately frozen feature exports",
            "No injury-input validation",
            "No executable depth or fill proof",
            "Future quote absence and retrospective rule metadata limit universe representativeness",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps({"matched_games": len(matches), "results": results}, indent=2))


if __name__ == "__main__":
    main()
