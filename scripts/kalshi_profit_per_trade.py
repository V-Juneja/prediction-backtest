"""Dollar-per-executed-order comparison; variants remain separate."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from scripts.verify_kalshi_replays import FOLDERS

OUT = Path("reports/kalshi/profit_per_trade_v1")
LATER = {
    "later_evaluation",
    "frozen_historical_replication",
    "replication_2025",
    "extension_reused",
}


def summarize(rows):
    if not rows:
        raise ValueError("Executed trades required")
    net = sum(r["net"] for r in rows)
    return {
        "trades": len(rows),
        "net": net,
        "mean_net_per_trade": net / len(rows),
        "mean_cost_per_trade": sum(r["cost"] for r in rows) / len(rows),
        "wins": sum(r["net"] > 0 for r in rows),
        "losses": sum(r["net"] < 0 for r in rows),
        "distinct_events": len({r["event"] for r in rows}),
    }


def main():
    aggregate, later, hashes = [], [], {}
    for folder in FOLDERS:
        path = Path("reports/kalshi") / folder / "trades.json"
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        groups, splits = defaultdict(list), defaultdict(list)
        for row in json.loads(path.read_text()):
            groups[row["strategy"]].append(row)
            splits[row["strategy"], row["split"]].append(row)
        for strategy, rows in groups.items():
            aggregate.append(
                dict(
                    summarize(rows),
                    folder=folder,
                    strategy=strategy,
                    periods=sorted({r["split"] for r in rows}),
                )
            )
        for (strategy, split), rows in splits.items():
            if split in LATER:
                later.append(dict(summarize(rows), folder=folder, strategy=strategy, split=split))
    aggregate.sort(key=lambda r: r["mean_net_per_trade"], reverse=True)
    later.sort(key=lambda r: r["mean_net_per_trade"], reverse=True)
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "metric": "Sum exported baseline net PnL / number of executed orders, after modeled fees",
        "scope": "Descriptive dollar means under each experiment sizing rule, not a normalized investment recommendation",
        "pooling": "Within one source experiment and exact strategy identifier only; never pool copied controls or parameter variants across folders. All-period means weight individual trades, not split means",
        "limitations": [
            "Each order may have different quantity and capital committed",
            "Different observation periods, reused samples and dependent outcomes",
            "Low sample sizes, strategy selection, candle fills and historical fee assumptions remain",
            "The later slice and all-period mean answer different questions; both are shown",
        ],
        "input_trade_sha256": hashes,
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    for name, data in [("manifest", manifest), ("all_periods", aggregate), ("later_slices", later)]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    lines = [
        "# Net profit per trade",
        "",
        "Mean net dollars per executed order after modeled fees. Each exact source/strategy is separate; copied controls and variants are not pooled. Amounts depend on that experiment's actual sizing and capital limits.",
        "",
        "## Across all exported periods",
        "",
        "| Experiment / strategy | Trades | Net | Average net/trade | Average cost/trade |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in aggregate[:10]:
        lines.append(
            f"| {r['folder']} / {r['strategy']} | {r['trades']} | ${r['net']:.2f} | ${r['mean_net_per_trade']:.2f} | ${r['mean_cost_per_trade']:.2f} |"
        )
    lines += [
        "",
        "## Later evaluation slices",
        "",
        "| Experiment / strategy | Slice | Trades | Net | Average net/trade |",
        "|---|---|---:|---:|---:|",
    ]
    for r in later[:10]:
        lines.append(
            f"| {r['folder']} / {r['strategy']} | {r['split']} | {r['trades']} | ${r['net']:.2f} | ${r['mean_net_per_trade']:.2f} |"
        )
    lines += [
        "",
        "These are selected historical results, not live earnings or validated forecasts. A high per-order dollar mean can result from larger positions or a few favorable outcomes. Trade counts, mean entry cost, controls and source experiment limitations must accompany the mean.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"all_periods_leader": aggregate[0], "later_slice_leader": later[0]}))


if __name__ == "__main__":
    main()
