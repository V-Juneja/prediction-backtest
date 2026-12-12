"""Build retail predictors from each release's own pre-release public versions."""

import json
import math
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_retail_card_versions import SOURCE as CARD_SOURCE
from scripts.collect_retail_releases import OUT, SOURCE
from scripts.extract_cpi_vintages import shift
from scripts.extract_retail_releases import DATA
from scripts.retail_card_inputs import card_feature, history, parse, select
from scripts.retail_vintage_inputs import parse_csv

FEATURES = DATA.with_name("features.json")


def component_features(auto, fuel, target):
    previous = shift(target, -1)
    a = {day[:7]: float(v) for day, v in auto if v not in ("", ".")}
    if target not in a or previous not in a:
        return None
    grouped = {
        month: [float(v) for day, v in fuel if day[:7] == month and v not in ("", ".")]
        for month in (target, previous)
    }
    if any(len(values) < 3 for values in grouped.values()):
        return None
    means = {k: sum(v) / len(v) for k, v in grouped.items()}
    return [
        100 * math.log(a[target] / a[previous]),
        100 * math.log(means[target] / means[previous]),
    ]


def main():
    releases = json.loads(DATA.read_text())["first_releases"]
    collection = json.loads((OUT / "component_collection.json").read_text())
    cards = json.loads((OUT / "card_collection.json").read_text())
    if not collection["complete"] or not cards["complete"]:
        raise ValueError("Incomplete source collection")
    components = {
        (m["series"], m["vintage"]): (p, m)
        for p, m in RawStore().iter_records(SOURCE)
        if m.get("series") in ("TOTALSA", "GASREGW")
    }
    versions = {
        (m["kind_format"], m["commit_sha"]): (p, m)
        for p, m in RawStore().iter_records(CARD_SOURCE)
        if m.get("kind") == "card_version_csv"
    }
    commits = history()
    labels = {r["target"]: r for r in releases}
    rows, excluded = [], []
    for release in releases:
        target, cutoff = release["target"], release["decision"]
        reasons = []
        if cutoff is None or release["change"] is None or release["change"]["headline"] is None:
            excluded.append({"target": target, "reasons": ["uncertified_label_or_decision"]})
            continue
        vintage = (datetime.fromtimestamp(cutoff, UTC).date() - timedelta(days=1)).isoformat()
        available = int(
            (datetime.fromisoformat(vintage) + timedelta(days=1))
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .timestamp()
        )
        if available >= cutoff:
            raise ValueError("Future component vintage")
        inputs, hashes = {}, {}
        for series in ("TOTALSA", "GASREGW"):
            payload, meta = components[(series, vintage)]
            key = series + ":" + vintage
            if meta["sha256"] != collection["source_sha256"][key]:
                raise ValueError("Component source hash mismatch")
            inputs[series] = parse_csv(payload, series, vintage)
            hashes[key] = meta["sha256"]
        component = component_features(inputs["TOTALSA"], inputs["GASREGW"], target)
        if component is None:
            reasons.append("missing_auto_or_fuel")
        candidates = []
        for kind in ("daily", "monthly"):
            version = select(commits[kind], cutoff)
            if version is None:
                continue
            payload, meta = versions[(kind, version["sha"])]
            key = kind + ":" + version["sha"]
            if meta["sha256"] != cards["source_sha256"][key]:
                raise ValueError("Card source hash mismatch")
            feature = card_feature(parse(payload, kind, version["available"]), target)
            if feature:
                candidates.append(
                    {
                        **feature,
                        "kind": kind,
                        "commit": version["sha"],
                        "available": version["available"],
                        "sha256": meta["sha256"],
                    }
                )
        chosen = (
            min(candidates, key=lambda r: (r["lag"], r["kind"] != "monthly"))
            if candidates
            else None
        )
        if chosen is None:
            reasons.append("missing_or_stale_card")
        ar = []
        for lag in (1, 2, 3):
            prior = labels.get(shift(target, -lag))
            if (
                prior is None
                or prior["available"] >= cutoff
                or prior["change"] is None
                or prior["change"]["headline"] is None
            ):
                reasons.append("missing_prior_first_release")
                break
            ar.append(float(prior["change"]["headline"]))
            hashes["label:" + prior["target"]] = prior["raw_sha256"]
        if reasons:
            excluded.append({"target": target, "reasons": reasons})
            continue
        rows.append(
            {
                "target": target,
                "decision": cutoff,
                "available": release["available"],
                "headline": float(release["change"]["headline"]),
                "card": chosen,
                "features": ar
                + [chosen["growth"], chosen["lag"], int(chosen["kind"] == "monthly")]
                + component,
                "component_vintage": vintage,
                "component_available": available,
                "source_sha256": hashes,
                "label_sha256": release["raw_sha256"],
            }
        )
    result = {
        "rows": rows,
        "excluded": excluded,
        "exclusion_counts": dict(Counter(r for row in excluded for r in row["reasons"])),
        "scope": "Own-cutoff public vintage proxies; no latest-file backfills or missing-feature imputation",
    }
    FEATURES.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "complete_vectors": len(rows),
                "excluded": len(excluded),
                "exclusion_counts": result["exclusion_counts"],
            }
        )
    )


if __name__ == "__main__":
    main()
