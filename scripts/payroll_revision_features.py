"""Own-cutoff predictors, keeping missing releases and unknown labels excluded."""

import hashlib
import json
from collections import Counter

from scripts.extract_cpi_vintages import shift
from scripts.extract_payroll_revisions import DATA
from scripts.payroll_revision_inputs import monthly_changes

FEATURES = DATA.with_name("features.json")


def vector(release, snapshots, labels):
    cutoff, target = release["decision"], release["target"]
    if cutoff is None:
        return None, "holiday_decision"
    eligible = [s for s in snapshots if s["available"] < cutoff]
    if not eligible:
        return None, "missing_predecision_snapshot"
    snapshot = max(eligible, key=lambda r: r["available"])
    if snapshot["observations"].get(target) is not None:
        return None, "target_already_known_at_decision"
    changes = monthly_changes(snapshot["observations"], target)
    if changes is None:
        return None, "missing_consecutive_payroll_levels"
    priors = [labels.get(shift(target, -lag)) for lag in (1, 2, 3)]
    if any(
        r is None or r["available"] >= cutoff or r["revision_thousands"] is None for r in priors
    ):
        return None, "missing_consecutive_prior_revision_labels"
    return {
        "features": changes
        + [float(r["revision_thousands"]) for r in priors]
        + [int(target.endswith("-01"))],
        "snapshot_vintage": snapshot["vintage"],
        "snapshot_available": snapshot["available"],
        "snapshot_sha256": snapshot["raw_sha256"],
        "prior_revision_sha256": {r["target"]: r["raw_sha256"] for r in priors},
    }, None


def main():
    source = json.loads(DATA.read_text())
    labels = {r["target"]: r for r in source["releases"]}
    if len(labels) != len(source["releases"]):
        raise ValueError("Duplicate report target")
    rows, excluded = [], []
    for release in source["releases"]:
        if release["revision_thousands"] is None:
            excluded.append({"target": release["target"], "reason": "uncertified_revision"})
            continue
        features, reason = vector(release, source["snapshots"], labels)
        if features is None:
            excluded.append({"target": release["target"], "reason": reason})
        else:
            rows.append({**release, **features, "label": float(release["revision_thousands"])})
    result = {
        "rows": rows,
        "excluded": excluded,
        "exclusion_counts": dict(Counter(r["reason"] for r in excluded)),
        "release_data_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
    }
    FEATURES.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps({"complete_vectors": len(rows), "exclusion_counts": result["exclusion_counts"]})
    )


if __name__ == "__main__":
    main()
