"""Consolidate forecasting results with sample/cohort and capital context."""

import json
from pathlib import Path

import numpy as np


def main():
    root = Path("reports/kalshi")
    sections = []
    summary = {}
    for name in ("weather_model_replay_v1", "nba_model_replay_v1", "cpi_rounding_replay_v2"):
        folder = root / name
        results = json.loads((folder / "results.json").read_text())
        pred = json.loads((folder / "predictions.json").read_text())
        trades = json.loads((folder / "trades.json").read_text())
        # Use the explicitly archived later-event membership from trade split plus
        # preserve forecast scoring scope as all available predictions, not trade-only.
        scores = {}
        for model in sorted({x["model"] for x in pred}):
            pp = [x for x in pred if x["model"] == model]
            p = np.clip([x["p"] for x in pp], 1e-6, 1 - 1e-6)
            y = np.array([x["outcome"] for x in pp])
            mid = np.clip([(x["bid"] + x["ask"]) / 2 for x in pp], 1e-6, 1 - 1e-6)
            scores[model] = {
                "forecast_rows": len(pp),
                "events": len({x["event"] for x in pp}),
                "brier": float(np.mean((p - y) ** 2)),
                "market_brier": float(np.mean((mid - y) ** 2)),
                "logloss": float(-np.mean(y * np.log(p) + (1 - y) * np.log1p(-p))),
                "market_logloss": float(-np.mean(y * np.log(mid) + (1 - y) * np.log1p(-mid))),
                "scope": "All available predictions; weather contract rows are correlated, not independent events",
            }
        summary[name] = {"scores": scores, "results": results}
        sections += [
            "",
            f"## {name}",
            "",
            "| Model | Earlier events / ROI | Later events / ROI | Later ROI +2¢ | Later net dollars | Later return on $10,000 account |",
            "|---|---|---|---:|---:|---:|",
        ]
        for model in sorted({x["model"] for x in results}):

            def get(split, slip, results=results, model=model):
                return next(
                    x
                    for x in results
                    if x["model"] == model and x["split"] == split and x["slippage"] == slip
                )

            a = get("development", 0)
            b = get("later_evaluation", 0)
            c = get("later_evaluation", 0.02)
            sections.append(
                f"| {model} | {a['events']} / {a['roi'] * 100:.2f}% | {b['events']} / {b['roi'] * 100:.2f}% | {c['roi'] * 100:.2f}% | ${b['net']:.2f} | {b['net'] / 100:.2f}% |"
            )
        if name.startswith("nba"):
            later_events = {x["event"] for x in trades if x["split"] == "later_evaluation"}
            later_pred = [
                x for x in pred if x["event"] in later_events and x["model"] == "injury_impact"
            ]
            coverage = {
                "later_traded_events_with_forecasts": len(later_pred),
                "with_available_injury_input": sum(x["availability_used"] for x in later_pred),
            }
            summary[name]["injury_coverage"] = coverage
            sections += [
                "",
                f"Injury coverage among later traded events: {coverage['with_available_injury_input']}/{coverage['later_traded_events_with_forecasts']}. These later returns cannot validate an injury-input edge. The later period is playoffs; the earlier period is primarily regular season. Rest/travel lost in the earlier period and has fewer than 20 later bets. Its positive later result is a fragile candidate, not validation.",
            ]
        elif name.startswith("weather"):
            sections += [
                "",
                "Weather uses an empirical Gaussian forecast-error model trained only on already settled earlier days. The official settlement temperature is a target label, never a current-day input. Availability lags of 6h and 12h after model initialization are unverified sensitivities. Every later weather model here loses after generic fees.",
            ]
        if name.startswith("cpi"):
            sections += [
                "",
                "CPI uses a simple trailing-release distribution, with a fixed calendar decision at noon UTC on the first day following the target month and at most a seven-day entry window. The earlier open-plus-24h version produced zero usable predictions and is preserved as v1. This v2 repair is exploratory. Only 12 later monthly bets are available; all variants lose. This is a rounding sensitivity test, not a CPI component nowcast.",
            ]
    rep = root / "nba_replication_v2"
    if (rep / "results.json").exists():
        rr = json.loads((rep / "results.json").read_text())
        summary["nba_replication_v2"] = {"results": rr}
        sections += [
            "",
            "## Earlier-season NBA replication",
            "",
            "Same model settings and entry rule, applied to 2025 playoffs using a separately reconstructed feature export. This is exploratory replication, not a new untouched holdout.",
            "",
            "| Model | Bets | ROI after estimated fees | ROI +1¢ | ROI +2¢ | Net dollars |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for model in ("elo_baseline", "rest_travel"):
            values = {r["slippage"]: r for r in rr if r["model"] == model}
            b = values[0]
            sections.append(
                f"| {model} | {b['events']} | {100 * b['roi']:.2f}% | {100 * values[0.01]['roi']:.2f}% | {100 * values[0.02]['roi']:.2f}% | ${b['net']:.2f} |"
            )
        sections += [
            "",
            "The rest/travel addition underperforms the Elo-only control and loses after one cent of extra execution cost. Both event-bootstrap intervals include losses and gains. NBA playoff games within a series may be dependent. The 2026 +38.60% result is not a consistent replicated edge.",
        ]
    overlay = root / "portfolio_overlay_replay_v1"
    if (overlay / "results.json").exists():
        rr = json.loads((overlay / "results.json").read_text())
        summary["portfolio_overlay_replay_v1"] = {"results": rr}
        sections += [
            "",
            "## Portfolio overlays: original ideas 98 and 99",
            "",
            "| Configuration | Bets | Net dollars | ROI on purchase cost | Realized drawdown dollars |",
            "|---|---:|---:|---:|---:|",
        ]
        for r in rr:
            if r["slippage_per_leg"] == 0:
                sections.append(
                    f"| {r['strategy']} | {r['trades']} | ${r['net']:.2f} | {100 * r['roi']:.2f}% | ${r['max_realized_drawdown']:.2f} |"
                )
        sections += [
            "",
            "Quarter-Kelly changes exposure, not the quality of forecast probabilities. At the $10,000 balance it does not bind before the 100-unit/event limits in these NBA signals. At $1,000 it reduces dollar drawdown but also changes PnL; the rest/travel model turns negative. Raising the weather event cap increases gross exposure and drawdown, and can change which later entries are funded. These are risk sensitivities on unvalidated signals, not new profit evidence. Drawdown uses acquisition-cost equity, not full mark-to-market prices.",
        ]
    for directory, title, chosen in [
        (
            "intraday_weather_v2",
            "Intraday observation models and climatology",
            lambda r: ":lag30m" in r["model"],
        ),
        ("weather_variant_replay_v1", "Two-model and forecast-update variants", lambda r: True),
    ]:
        folder = root / directory
        if not (folder / "results.json").exists():
            continue
        rr = json.loads((folder / "results.json").read_text())
        summary[directory] = {"results": rr}
        sections += [
            "",
            "## " + title,
            "",
            "All results below are separate exploratory simulations. They overlap in events and must not be added as independent portfolio profits.",
            "",
            "| Model | Earlier bets / ROI | Later bets / ROI | Later ROI +2¢ | Later net dollars |",
            "|---|---|---|---:|---:|",
        ]
        for model in sorted({r["model"] for r in rr if chosen(r)}):
            values = {(r["split"], r["slippage"]): r for r in rr if r["model"] == model}
            a = values[("development", 0)]
            b = values[("later_evaluation", 0)]
            c = values[("later_evaluation", 0.02)]
            sections.append(
                f"| {model} | {a['events']} / {a['roi'] * 100:.2f}% | {b['events']} / {b['roi'] * 100:.2f}% | {c['roi'] * 100:.2f}% | ${b['net']:.2f} |"
            )
        if directory == "intraday_weather_v2":
            alignment = json.loads((folder / "source_alignment.json").read_text())
            audit = {}
            for kind in ("high", "low"):
                dif = [x["official_minus_metar"] for x in alignment if x["kind"] == kind]
                audit[kind] = {
                    "days": len(dif),
                    "mean_difference_F": float(np.mean(dif)) if dif else None,
                    "max_absolute_difference_F": max(map(abs, dif), default=None),
                }
            summary[directory]["source_alignment"] = audit
            sections += [
                "",
                "METAR valid time plus 5/30/90-minute lags is assumed availability. The 30-minute table is shown here; all variants remain in JSON. Official Weather Company targets differ from METAR daily extremes by up to 3°F. High-temperature versions lose later; low-temperature versions have positive later slices but lose earlier. The initial one-bracket low sample was underpowered and is preserved separately; v2 expands every listed bracket at the same fixed entry without outcome selection.",
            ]
        else:
            paired = json.loads((folder / "paired_controls.json").read_text())
            summary[directory]["paired_controls"] = paired
            sections += [
                "",
                "Forecast-update and old-forecast controls share the same major-update-day trigger and entry times. The newer forecasts improve paired Brier scores slightly, but the weekly-block interval crosses zero and both remain worse than market probabilities in the later comparison. The 17-bet positive update slice is an unvalidated candidate. At 100 units it earns about $366 before extra slippage, or 3.66% of the $10,000 account; it is not a 49.8% account return. Missing runs remain missing.",
            ]
            capacity = json.loads((folder / "capacity_sensitivity.json").read_text())
            summary[directory]["capacity_sensitivity"] = capacity
            sections += [
                "",
                "The 6-hour update version earns approximately $3.24 / $33.09 / $331.72 at 1 / 10 / 100 units after the two-cent execution stress in this slice. This does not establish that 100 units could have filled. Entry-hour volume ranges from 13 to about 795 units; no selected entry has 1,000 units of observed hour volume, and volume is not displayed depth.",
            ]
    out = root / "evidence_suite_v1"
    (out / "forecast_summary.json").write_text(json.dumps(summary, indent=2))
    (out / "FORECAST_RESULTS.md").write_text(
        "# Forecast strategy tests\n" + "\n".join(sections) + "\n"
    )
    print("Wrote forecast results for", len(summary), "datasets")


if __name__ == "__main__":
    main()
