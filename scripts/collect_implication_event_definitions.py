"""Cache explicit season event metadata and document congressional rule conflicts."""

import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.collect_implication_catalog import SOURCE


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.5)
    cache = {m["url"]: p for p, m in store.iter_records(SOURCE) if m.get("kind") == "event"}
    events = {}
    conflicts = []
    control_rows = {}
    for payload, meta in store.iter_records(SOURCE):
        if meta.get("kind") != "markets":
            continue
        for m in json.loads(payload)["markets"]:
            series = m["ticker"].split("-")[0]
            if series in ("HOUSE", "KXHOUSE", "SENATE", "KXSENATE"):
                control_rows[m["ticker"]] = m
            if series in ("KXNBA", "KXNBAEAST", "KXNBAWEST"):
                events[m["event_ticker"]] = None
            if "Clarification (11/12/26)" in m.get("rules_secondary", ""):
                conflicts.append(
                    {
                        "ticker": m["ticker"],
                        "reason": "Retroactive metadata includes early-settlement and entry-cohort compensation amendment; original version and position eligibility required",
                        "rules_secondary": m["rules_secondary"],
                    }
                )
    for event in sorted(events):
        url = BASE + "/events/" + event
        if url not in cache:
            response = client.get(url, params={"with_nested_markets": "false"})
            store.write_raw(
                SOURCE,
                "event-" + uuid4().hex,
                response.content,
                {"url": url, "params": {"with_nested_markets": "false"}, "kind": "event"},
            )
            cache[url] = response.content
        doc = json.loads(cache[url])
        events[event] = doc["event"]
        print(
            event,
            {
                k: events[event].get(k)
                for k in ("title", "sub_title", "strike_date", "strike_period")
            },
            flush=True,
        )
    out = Path("reports/kalshi/implication_catalog_v1")
    (out / "event_definitions.json").write_text(json.dumps(events, indent=2))
    unique = {r["ticker"]: r for r in conflicts}
    (out / "majority_control_exclusions.json").write_text(
        json.dumps(
            {
                "original_id": 12,
                "status": "unsupported_payoff_and_vintage_definition",
                "rule_conflicts": list(unique.values()),
                "control_series_resolved_markets": len(control_rows),
                "queried_control_series": ["HOUSE", "KXHOUSE", "SENATE", "KXSENATE"],
                "scope": "Source-level rejection of available seat amendments and absent resolved control legs; not a historical no-arbitrage result",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
