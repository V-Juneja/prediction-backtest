"""Report fixed economic blend against the matched national polling control."""

import json

from scripts.kalshi_poll_fundamentals_model import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    metrics = []
    lines = [
        "# National polls plus fundamentals (#72)",
        "",
        "Exploratory national popular-vote subset: fixed 25% economic forecast / 75% poll-margin blend against a national polls-only control. All inputs are normalized to two-party margins. These are not Electoral College winner forecasts.",
        "",
        "| Model | Orders | Wins | Net | Net/order | Mean cost | +2-cent net |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        if result["slippage"] != 0:
            continue
        model = result["model"]
        rows = [r for r in trades if r["strategy"] == model]
        stress = next(r for r in results if r["model"] == model and r["slippage"] == 0.02)
        n = len(rows)
        metric = {
            "model": model,
            "trades": n,
            "wins": sum(r["net"] > 0 for r in rows),
            "net": result["net"],
            "mean_net_per_trade": result["net"] / n if n else None,
            "mean_cost_per_trade": sum(r["cost"] for r in rows) / n if n else None,
            "stress_net": stress["net"],
            "stress_trades": stress["trades"],
            "correlated_election_clusters": 1,
        }
        metrics.append(metric)
        lines.append(
            f"| {model} | {n} | {metric['wins']} | ${result['net']:.2f} | {metric['mean_net_per_trade']} | {metric['mean_cost_per_trade']} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "The blend buys 100 Republican popular-vote NO contracts at 69 cents and loses $70.50 after fees. The control buys 100 Democratic popular-vote NO contracts at 32 cents and profits $66.47 after fees. Both enter at the same first eligible hourly close. Each model has a separate $100 election cap and $10,000 cash-funded account. One trade per model is one election, not independent trading validation.",
        "",
        "Economic forecast pages were captured before the election on August 23 and November 1, 2024. Availability begins at capture plus one hour, conservatively preserving stale forecasts until the next observed capture. Earlier final ex ante forecasts come from Table 5 of the publisher's November 2022 update. Six prior elections calibrate mean errors and Student-t uncertainty. The fixed blend worsens this trading outcome; there is no evidence here to promote it.",
        "",
        "Current poll toplines come from a post-election archive with ingestion-time availability proxies; original corrections and receipts remain unverified. Historical house corrections use earlier cycles only. Earlier calibration uses final election-eve forecasts, which differs from the earlier current trading dates. Current terms are not authenticated original rule versions. Reused quotes and known 2024 outcomes make this exploratory, and candle prices do not establish executable depth. Do not extrapolate the control's $66.47 one-order average as future expected profit.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
