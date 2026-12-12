"""Re-decode original point rows and verify fixed cohort/query membership."""

import io
import json
import tempfile

import pandas as pd
import pyreadr

from pp.data.store import RawStore
from scripts.kalshi_nba_prop_model import OUT, SPEC, point_boxes
from scripts.nba_injury_player_inputs import game_table


def main():
    store = RawStore()
    original = {m["sha256"]: p for p, m in store.iter_records("local_nba_injury_inputs_v1") if m["kind"] == "local_player_box_rds"}
    total = 0
    for payload, meta in store.iter_records("local_nba_prop_stats_v1"):
        with tempfile.NamedTemporaryFile(suffix=".rds") as f:
            f.write(original[meta["original_rds_sha256"]]); f.flush()
            decoded = next(iter(pyreadr.read_r(f.name).values()))
        assert decoded[["game_id", "athlete_id", "points"]].to_csv(index=False).encode() == payload
        total += len(decoded)
    frame, _ = point_boxes()
    spec = json.loads(SPEC.read_text())
    older = frame[frame.season == 2025]
    unknown = set(older[older.minutes.isna()].athlete_id)
    totals = {}
    for identity, minutes in zip(older.athlete_id, older.minutes):
        if identity not in unknown:
            totals[identity] = totals.get(identity, 0) + float(minutes)
    ranked = sorted(totals, key=lambda player: (-totals[player], player))[:10]
    assert ranked == spec["selected_player_ids"]
    games = [g for g in game_table(frame) if spec["evaluation_start"] <= g["game_date"] <= spec["evaluation_end"]]
    events = {"KXNBAPTS-26JAN" + g["game_date"][-2:] + g["away"] + g["home"] for g in games}
    actual, catalog = set(), {}
    for payload, meta in store.iter_records("kalshi_nba_props_catalog_v1"):
        doc = json.loads(payload)
        assert not doc.get("cursor")
        actual.add((meta["url"].split("/trade-api/v2")[-1], meta["params"]["event_ticker"]))
        catalog.update({m["ticker"]: m for m in doc["markets"]})
    assert actual == {(endpoint, event) for endpoint in ("/markets", "/historical/markets") for event in events}
    audit = json.loads((OUT / "contract_audit.json").read_text())
    windows = {m["ticker"]: m["params"] for _, m in store.iter_records("kalshi_nba_prop_candles_v1") if m.get("kind") == "candles"}
    for row in audit["admitted"]:
        assert windows[row["ticker"]] == {"start_ts": int(pd.Timestamp(row["decision"]).timestamp()) + 60, "end_ts": int(pd.Timestamp(row["start"]).timestamp()) - 1, "period_interval": 1}
        market = catalog[row["ticker"]]
        assert float(market["settlement_value_dollars"]) == row["settlement_value"]
        if row["entered_observed"]:
            assert row["settlement_value"] == int(row["actual_points"] >= row["threshold"])
    result = {"status": "passed", "original_point_rows": total, "fixed_player_cohort": len(ranked), "exhausted_event_queries": len(actual), "fixed_minute_windows": len(audit["admitted"]), "retained_uncertain_or_no_entry_contracts": sum(not r["entered_observed"] for r in audit["admitted"]), "limitations": "Immutable original conversion, membership and observed payouts only; original delivery, amendments and execution size remain unverified."}
    (OUT / "source_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
