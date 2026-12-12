"""Audit first-observable source membership and older-cycle forecast calibration."""

import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

from scripts.collect_electoral_vote_reports import OUT
from scripts.extract_electoral_vote_polls import DATA
from scripts.kalshi_poll_model import ALIASES, STATES


def main():
    polls = json.loads(DATA.read_text())["polls"]
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    cal = json.loads((OUT / "calibration.json").read_text())
    aliases = json.loads(ALIASES.read_text())["aliases"]
    assert len(cal["residuals"]) >= 20 and len(cal["cycles"]) >= 3 and max(cal["cycles"]) < 2024
    state_codes = set(
        json.loads(Path("data/derived/poll_aggregation_v1/fec_2024.json").read_text())["states"]
    )
    for row in cal["residuals"]:
        assert row["state"] in state_codes
        assert row["house_training_cycles"] and max(row["house_training_cycles"]) < row["cycle"]
    for row in forecasts:
        available = [
            dict(p, pollster=aliases.get(p["pollster"], p["pollster"]))
            for p in polls
            if p["state"] == STATES[row["state"]] and p["available"] <= row["decision"]
        ]

        def key(p):
            return tuple(
                p[k]
                for k in (
                    "pollster",
                    "start_date",
                    "end_date",
                    "dem_pct",
                    "gop_pct",
                    "report_date",
                    "available",
                    "raw_sha256",
                )
            )

        assert sorted(key(p) for p in available) == sorted(key(p) for p in row["source_poll_keys"])
        grouped = defaultdict(list)
        cutoff = date.fromisoformat(row["date"])
        for p in available:
            if 0 <= (cutoff - date.fromisoformat(p["end_date"])).days <= 21:
                grouped[p["pollster"]].append(p)
        assert len(grouped) >= 2
        members = {p["pollster"]: p for p in row["aggregate"]["members"]}
        assert set(members) == set(grouped)
        numerator = denominator = 0
        for name, rows in grouped.items():
            latest = max(p["end_date"] for p in rows)
            margins = {p["dem_pct"] - p["gop_pct"] for p in rows if p["end_date"] == latest}
            weight = 2 ** (-(cutoff - date.fromisoformat(latest)).days / 7)
            m = members[name]
            assert m["end_date"] == latest and math.isclose(
                m["raw_margin"], sum(margins) / len(margins)
            )
            assert math.isclose(m["weight"], weight)
            numerator += weight * (m["raw_margin"] + m["correction"])
            denominator += weight
        assert math.isclose(row["aggregate"]["margin"], numerator / denominator, abs_tol=1e-10)
        assert row["bias"] == cal["bias"] and row["sigma"] == cal["sigma"]
    result = {
        "status": "passed",
        "forecasts_checked": len(forecasts),
        "calibration_state_cycles": len(cal["residuals"]),
        "calibration_cycles": cal["cycles"],
        "poll_data_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "scope": "As-of published-table membership and prior-cycle calibration; does not authenticate original receipts, all pollster identities or executable fills",
    }
    (OUT / "forecast_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
