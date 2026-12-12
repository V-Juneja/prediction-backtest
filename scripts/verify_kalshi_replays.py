"""Independent exported-log cash and exposure audit, using only stdlib."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path("reports/kalshi")
FOLDERS = (
    "evidence_suite_v1",
    "weather_model_replay_v1",
    "nba_model_replay_v1",
    "cpi_rounding_replay_v2",
    "deadline_replay_v1",
    "lead_lag_replay_v1",
    "duplicate_payoff_replay_v1",
    "nba_replication_v2",
    "portfolio_overlay_replay_v1",
    "intraday_weather_v2",
    "weather_variant_replay_v1",
    "weather_replication_v1",
    "expiry_calibration_v1",
    "forecast_blend_v1",
    "unemployment_v1",
    "gdpnow_v1",
    "spf_dispersion_v1",
    "cpi_base_effects_v1",
    "ppi_model_v2",
    "payroll_revisions_v1",
    "payroll_consensus_v1",
    "poll_aggregation_v1",
    "joint_poll_v1",
    "poll_fundamentals_v1",
    "incumbency_poll_v1",
    "nba_series_v1",
    "series_union_v1",
    "championship_progression_v1",
    "tournament_rounds_v1",
    "mlb_weather_v1",
    "nba_injury_v1",
    "nba_props_v1",
    "rain_amount_v1",
    "holiday_filter_v1",
    "claims_calendar_v1",
    "rain_occurrence_v1",
    "range_replication_v2",
    "winner_qualification_v1",
)


def verify(folder):
    results = json.loads((folder / "results.json").read_text())
    rows = json.loads((folder / "trades.json").read_text())
    groups = defaultdict(list)
    for r in rows:
        assert r["exited"] > r["entered"], "Invalid lifetime"
        assert (
            r["contracts"] > 0
            and r["cost"] > 0
            and (r["payout"] >= 0 or r.get("exit_is_trade", False))
        )
        assert abs(r["net"] - (r["payout"] - r["cost"])) < 1e-7
        assert r["payout"] <= r["contracts"] * r["legs"] + 1e-7
        groups[(r["strategy"], r["split"])].append(r)
    checked = 0
    for r in results:
        slip = r.get("slippage", r.get("slippage_per_leg"))
        if slip != 0:
            continue
        key = (r.get("strategy", r.get("model")), r["split"])
        trades = groups[key]
        assert abs(sum(t["net"] for t in trades) - r["net"]) < 1e-6
        assert len(trades) == r["trades"]
        initial = float(r.get("bankroll", 10000))
        cap = float(r.get("event_cash_cap", 100))
        cash = initial
        exposure = defaultdict(float)
        timeline = []
        for t in trades:
            timeline.extend([(t["entered"], 1, t), (t["exited"], 0, t)])
        for _, is_entry, t in sorted(timeline, key=lambda x: (x[0], x[1])):
            if is_entry:
                if r.get("sizing_mode") == "quarter_kelly":
                    equity = cash + sum(exposure.values())
                    assert t["cost"] <= equity * r["per_contract_fraction"] + 1e-6, (
                        "Per-contract sizing cap exceeded"
                    )
                cash -= t["cost"]
                exposure[t["event"]] += t["cost"]
                assert cash >= -1e-6, "Borrowed cash"
                assert exposure[t["event"]] <= cap + 1e-6, "Event cap exceeded"
            else:
                cash += t["payout"]
                assert cash >= -1e-6, "Exit fees require borrowed cash"
                exposure[t["event"]] -= t["cost"]
        assert abs(cash - initial - r["net"]) < 1e-6
        assert all(abs(v) < 1e-6 for v in exposure.values())
        checked += 1
    manifest = json.loads((folder / "manifest.json").read_text())
    for path, digest in manifest.get("feature_hashes", {}).items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, (
            "Feature hash mismatch"
        )
    return {
        "folder": str(folder),
        "baseline_result_groups": checked,
        "trade_rows": len(rows),
        "status": "passed",
    }


def main():
    result = [verify(ROOT / f) for f in FOLDERS]
    (ROOT / "evidence_suite_v1/independent_verification.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
