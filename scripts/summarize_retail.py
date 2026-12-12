"""Report retail input feasibility without inventing an execution result."""

import hashlib
import json

from scripts.collect_retail_releases import OUT


def main():
    paths = {
        name: OUT / (name + ".json")
        for name in ("input_audit", "forecasts", "component_collection", "card_collection")
    }
    data = {name: json.loads(path.read_text()) for name, path in paths.items()}
    audit, forecasts = data["input_audit"], data["forecasts"]["forecasts"]
    admitted_targets = {r["target"] for r in audit["admitted"]}
    forecast_targets = {r["target"] for r in forecasts}
    overlap = sorted(admitted_targets & forecast_targets)
    result = {
        "original_id": 47,
        "status": "input_feasibility_only_no_trading_result",
        "catalog_contracts": audit["catalog_contracts"],
        "definition_admitted_contracts": len(audit["admitted"]),
        "calibrated_target_months": len(forecast_targets),
        "admitted_forecast_overlap": overlap,
        "trades": None,
        "net_profit": None,
        "profit_per_trade": None,
        "input_sha256": {
            name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()
        },
    }
    if overlap:
        raise RuntimeError(
            "New admitted forecast coverage requires a quote replay, not a feasibility-only report"
        )
    (OUT / "feasibility.json").write_text(json.dumps(result, indent=2) + "\n")
    (OUT / "REPORT.md").write_text(
        "# Retail-sales nowcast feasibility\n\n"
        f"Original strategy 47 remains unsupported for a trading-performance claim. {audit['catalog_contracts']} contract outcomes agree numerically with first-release RSAFS headlines, but 80 newer contracts lack an explicit Census advance headline definition and their current series metadata lists BLS jobs/CPI sources. Those contracts are excluded. Current series metadata is not an authenticated historical rule version.\n\n"
        "Five legacy August 2023 contracts have explicit Census advance retail-and-food-services definitions and matching first releases. They precede the calibrated forecast window. No definition-admitted contract overlaps the calibrated forecasts, so no quote replay is presented. Profit and trade counts are missing, not zero.\n\n"
        "Inputs: 59 SHA-pinned Opportunity Insights versions, 166 dated vehicle/fuel snapshots, 83 first-observed releases, 61 complete historical vectors, 93 prequential raw forecasts, and 57 calibrated forecasts across three models and 19 target months. The first calibrated target is June 2024, the last October 2026. Each vector uses its own pre-release versions. Missing/stale inputs remain excluded; calibration gates were not reduced.\n\n"
        "Remaining needs: authenticated retail underlying/source definitions and original calendars, a broader overlap of verified contracts and dated feature histories, original publication receipts, and executable quotes/depth. Git timestamps and ALFRED vintage dates remain public availability proxies.\n"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
