"""Descriptive settlement-PnL proxies; never claim a mark-to-market Sharpe."""

import hashlib
import json
import math
import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.verify_kalshi_replays import FOLDERS

OUT = Path("reports/kalshi/settlement_risk_v1")
EVALUATION = {
    "later_evaluation",
    "frozen_historical_replication",
    "replication_2025",
    "extension_reused",
}


def metric(rows, bankroll=10000):
    if not rows or bankroll <= 0:
        raise ValueError("Trades and positive initial equity required")
    start = datetime.fromtimestamp(min(r["entered"] for r in rows), UTC).date()
    end = datetime.fromtimestamp(max(r["exited"] for r in rows), UTC).date()
    pnl = defaultdict(float)
    for row in rows:
        pnl[datetime.fromtimestamp(row["exited"], UTC).date()] += row["net"]
    settlement_days = len(pnl)
    equity, returns = float(bankroll), []
    for i in range((end - start).days + 1):
        if equity <= 0:
            raise ValueError("Nonpositive book equity")
        change = pnl.get(start + timedelta(days=i), 0.0)
        returns.append(change / equity)
        equity += change
    deviation = statistics.stdev(returns) if len(returns) > 1 else 0
    ratio = math.sqrt(365) * statistics.mean(returns) / deviation if deviation > 0 else None
    return {
        "annualized_settlement_sharpe_proxy": ratio,
        "initial_book_equity": bankroll,
        "net": sum(r["net"] for r in rows),
        "trades": len(rows),
        "wins": sum(r["net"] > 0 for r in rows),
        "losses": sum(r["net"] < 0 for r in rows),
        "distinct_outcome_events": len({r["event"] for r in rows}),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "calendar_days": len(returns),
        "settlement_days": settlement_days,
        "passes_descriptive_sample_gate": len(returns) >= 30 and settlement_days >= 20,
        "daily_book_returns": returns,
    }


def baseline(row):
    return row.get("slippage", row.get("slippage_per_leg", 0)) == 0


def main():
    metrics, hashes = [], {}
    for folder in FOLDERS:
        path = Path("reports/kalshi") / folder / "trades.json"
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        results = json.loads(path.with_name("results.json").read_text())
        groups = defaultdict(list)
        for row in json.loads(path.read_text()):
            if row.get("split") in EVALUATION:
                groups[row["strategy"], row["split"]].append(row)
        for (strategy, split), rows in groups.items():
            matches = [
                r
                for r in results
                if baseline(r)
                and r.get("strategy", r.get("model")) == strategy
                and r.get("split") == split
            ]
            bankroll = matches[0].get("bankroll", 10000) if matches else 10000
            value = metric(rows, bankroll)
            value.pop("daily_book_returns")
            stress = next(
                (
                    r["net"]
                    for r in results
                    if r.get("strategy", r.get("model")) == strategy
                    and r.get("split") == split
                    and r.get("slippage", r.get("slippage_per_leg")) == 0.02
                ),
                None,
            )
            metrics.append(
                dict(value, folder=folder, strategy=strategy, split=split, stress_net=stress)
            )
    ranked = sorted(
        (
            r
            for r in metrics
            if r["passes_descriptive_sample_gate"]
            and r["annualized_settlement_sharpe_proxy"] is not None
        ),
        key=lambda r: r["annualized_settlement_sharpe_proxy"],
        reverse=True,
    )
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "scope": "Mechanical settlement-PnL proxy ranking, not validated comparable mark-to-market Sharpe ratios",
        "formula": "sqrt(365) * mean(daily book returns) / sample standard deviation; benchmark return assumed zero",
        "book_returns": "Recognize exported net PnL on UTC settlement/exit date; retain positions at acquisition cost until then; initial equity from baseline result or harness default $10,000",
        "window": "First executed entry through last exit within each separately identified evaluation slice, including zero-PnL calendar days in that span; not a common fixed calendar window",
        "sample_gate": "At least thirty calendar days and twenty distinct settlement dates; descriptive guard only, not a validity or significance test",
        "limitations": [
            "No daily liquidation/mark-to-market prices for held positions",
            "Different evaluation dates and trade-span windows prevent clean cross-strategy comparison",
            "Outcome dependence, serial correlation, reused samples and selection among variants are unadjusted",
            "Tiny frequent gains without observed tail losses can produce enormous proxy ratios",
            "Zero benchmark is an explicit assumption, not historical risk-free-rate subtraction",
            "Repeated controls/overlapping variants are listed separately, never pooled",
        ],
        "input_trade_sha256": hashes,
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "definition_source": "https://web.stanford.edu/~wfsharpe/art/sr/SR.htm",
    }
    for name, value in [("manifest", manifest), ("metrics", metrics), ("ranking", ranked)]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    lines = [
        "# Settlement-PnL risk proxy",
        "",
        "**No validated mark-to-market Sharpe winner is established.** These ratios ignore unrealized position price changes and assume a zero benchmark return.",
        "",
        "| Strategy | Evaluation | Annualized settlement proxy | Trades | Settlement dates | Net | Net at +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in ranked[:10]:
        stress = f"${r['stress_net']:.2f}" if r["stress_net"] is not None else "n.a."
        lines.append(
            f"| {r['folder']}:{r['strategy']} | {r['split']} | {r['annualized_settlement_sharpe_proxy']:.3f} | {r['trades']} | {r['settlement_days']} | ${r['net']:.2f} | {stress} |"
        )
    lines += [
        "",
        "Method: daily net settlement/exit PnL divided by prior acquisition-cost book equity, including idle days between first entry and last exit; sample standard deviation, sqrt(365) annualization and zero benchmark. Different windows are not made comparable by annualization. The sample gate does not establish statistical significance or remove missing tail losses. See manifest.json for every assumption.",
        "",
        "A complete Sharpe comparison needs a common evaluation window, daily liquidation or mark-to-market equity for open positions, a benchmark/cash-return convention and dependence-aware uncertainty. The conventional definition uses differential returns: [William Sharpe, 1994](https://web.stanford.edu/~wfsharpe/art/sr/SR.htm).",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(
        json.dumps(
            {
                "highest_descriptive_proxy": ranked[0] if ranked else None,
                "qualified_groups": len(ranked),
            }
        )
    )


if __name__ == "__main__":
    main()
