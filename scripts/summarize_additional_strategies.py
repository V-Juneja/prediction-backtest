"""Consolidate #94/#100 tests without ranking in-sample variations as new edges."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path("reports/kalshi")


def main():
    for folder, title in [
        ("expiry_calibration_v1", "Expiry-conditioned calibration (#94)"),
        ("forecast_blend_v1", "Fixed weather forecast blend (#100)"),
    ]:
        out = ROOT / folder
        manifest = json.loads((out / "manifest.json").read_text())
        results = json.loads((out / "results.json").read_text())
        predictions = json.loads((out / "predictions.json").read_text())
        lines = [
            "# " + title,
            "",
            manifest["scope"],
            "",
            "| Model | Period | Trades | Net | Cost ROI | Net with +2¢ |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for row in results:
            if row["slippage"] != 0 or row["split"] == "development" or not row["trades"]:
                continue
            stress = next(
                r
                for r in results
                if r["model"] == row["model"]
                and r["split"] == row["split"]
                and r["slippage"] == 0.02
            )
            lines.append(
                f"| {row['model']} | {row['split']} | {row['trades']} | ${row['net']:.2f} | {100 * row['roi']:.2f}% | ${stress['net']:.2f} |"
            )
        lines += [
            "",
            "Net is on a $10,000 starting account; cost ROI is not account return. Simulations hold to settlement, cap committed cash at $100 per event and units at 100, and assume candle-close fills with generic fees. No executable size or original receipt-time proof is supplied.",
        ]
        if folder == "expiry_calibration_v1":
            later = set(manifest["later_event_ids"])
            groups = defaultdict(lambda: defaultdict(list))
            for row in predictions:
                if row["event"] not in later:
                    continue
                key = (row["model"], row["horizon"], row["series"])
                groups[key][row["event"]].append(
                    ((row["estimated_p"] - row["y"]) ** 2, (row["p"] - row["y"]) ** 2)
                )
            scores = []
            for (model, horizon, series), events in sorted(groups.items()):
                values = np.array([np.mean(rows, axis=0) for rows in events.values()])
                scores.append(
                    {
                        "model": model,
                        "horizon": horizon,
                        "series": series,
                        "events": len(events),
                        "calibrated_brier": float(values[:, 0].mean()),
                        "market_decision_brier": float(values[:, 1].mean()),
                    }
                )
            (out / "scores.json").write_text(json.dumps(scores, indent=2))
            lines += [
                "",
                "Only the 24-hour high-temperature cell generated later orders in this sample. The expiry-conditioned rule lost $46.03 on 18 bets; the price-cell control lost $42.19 on 20. Other series/horizons lacked eligible signals or enough earlier settled cell events; zero trades is not evidence of profitability.",
                "",
                "The rule uses the recorded final close schedule as its horizon anchor; original schedule vintages are unverified. It estimates bias only from different events resolved strictly before the decision, averages residuals within events, shrinks toward the market, and enters at the exact next-hour quote. Missing quotes are not replaced by later favorable entries.",
            ]
        else:
            scores = json.loads((out / "scores.json").read_text())
            lines += [
                "",
                f"Common component rows: {manifest['common_rows']}; unmatched rows excluded: {manifest['unmatched_component_rows']}. Each control and the 50/50 blend uses exactly the same available contract/decision/entry rows. No high-temperature extension was run because the replication inputs cover only the morning low entry.",
                "",
                "The high blend loses later. The low blend remains positive in both reused later periods, but earns less than the ridge control: $108.29 versus $168.39 in the original later slice, and $62.87 versus $68.21 in the extension. After two-cent stress, the extension blend earns $18.87 versus ridge $26.21. This does not establish incremental value from the blend.",
                "",
                "The October–December period is a reused extension for this newly chosen blend, not an independent replication of it. Components were selected after prior exploratory results and share correlated station/forecast inputs.",
            ]
            lines += [
                "",
                "| Model | Period | Scored events | Event-weighted Brier |",
                "|---|---|---:|---:|",
            ]
            for row in scores:
                if row["split"] != "development" and row["events"]:
                    lines.append(
                        f"| {row['model']} | {row['split']} | {row['events']} | {row['event_average_brier']:.6f} |"
                    )
        (out / "REPORT.md").write_text("\n".join(lines) + "\n")
        print(folder, "summarized", len(predictions), "forecast rows")


if __name__ == "__main__":
    main()
