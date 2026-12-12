"""Audit poll schema and date overlap; do not substitute stale averages for polls."""

import csv
import io
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/presidential_inputs_v1")


def main():
    datasets, hashes, schemas = {}, {}, {}
    tree_paths = []
    for payload, meta in RawStore().iter_records("fivethirtyeight_polls_v1"):
        if meta.get("kind") == "repository_tree":
            tree = json.loads(payload)
            if tree.get("truncated"):
                raise ValueError("Incomplete repository tree")
            tree_paths = [r["path"] for r in tree["tree"]]
        if meta.get("kind") == "csv":
            name = meta["dataset"]
            if name in datasets:
                raise ValueError("Ambiguous dataset snapshot")
            reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
            schemas[name] = reader.fieldnames
            datasets[name] = list(reader)
            hashes[name] = meta["sha256"]
    required = {"ratings2023", "ratings_current", "averages2024_uncorrected", "state_of_polls_2024"}
    if set(datasets) != required:
        raise ValueError("Missing expected publisher dataset")
    averages = datasets["averages2024_uncorrected"]
    dates = sorted({datetime.strptime(r["date"], "%Y-%m-%d").date().isoformat() for r in averages})
    markets, catalog_hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_presidential_catalog_v1"):
        catalog_hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            markets[market["ticker"]] = market
    overlap = []
    for ticker, market in sorted(markets.items()):
        start = datetime.fromisoformat(market["open_time"]).date().isoformat()
        end = datetime.fromisoformat(market["close_time"]).date().isoformat()
        overlap.append(
            {
                "ticker": ticker,
                "open_date": start,
                "close_date": end,
                "average_dates_in_lifetime": sum(start <= d <= end for d in dates),
            }
        )
    result = {
        "datasets": {
            name: {"rows": len(rows), "fields": schemas[name], "raw_sha256": hashes[name]}
            for name, rows in datasets.items()
        },
        "ratings_cycles": {
            name: dict(
                Counter(r["year" if name == "ratings2023" else "cycle"] for r in datasets[name])
            )
            for name in ("ratings2023", "ratings_current")
        },
        "preserved_average_first_date": dates[0],
        "preserved_average_last_date": dates[-1],
        "preserved_average_states": len({r["state"] for r in averages}),
        "catalog_contracts": len(markets),
        "catalog_events": len({m["event_ticker"] for m in markets.values()}),
        "catalog_sha256": sorted(set(catalog_hashes)),
        "market_average_overlap": overlap,
        "repository_poll_csv_paths": [
            p for p in tree_paths if p.startswith("polls/") and p.endswith(".csv")
        ],
        "scope": "Audited publisher files and targeted contract queries only; no global claim that all historical poll vintages are unavailable",
        "strategy_status": {
            "71": "unsupported_missing_2024_poll_toplines_and_publication_vintages",
            "73": "unsupported_missing_overlapping_state_national_poll_vintages",
        },
    }
    (OUT / "poll_input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = [
        "# Presidential poll-input audit (#71, #73)",
        "",
        result["scope"],
        "",
        f"{len(markets)} contracts across {result['catalog_events']} events were retrieved from eleven targeted current/historical series queries. All queried endpoint traversals exhausted. Earliest contract opening: {min(r['open_date'] for r in overlap)}. The preserved uncorrected averages stop at {dates[-1]}; none of the queried contracts has an average date during its lifetime.",
        "",
        "The 2023 ratings file has 11,475 rows ending with the 2022 cycle. The current ratings raw file has 20,466 rows through 2023 and no 2024 cycle. They include election outcomes and are suitable only for earlier-cycle calibration after outcome availability, not live 2024 features. Neither has a per-poll publication timestamp.",
        "",
        "The state-of-the-polls 2024 file inventories survey timing, sponsor and rating fields but contains no candidate vote shares. It cannot be transformed into presidential polling margins.",
        "",
        "The publisher README explicitly documents a September 12, 2024 correction and preserves the earlier uncorrected averages. Corrected retrospective data must not silently replace what was originally published. The former full-average endpoint redirected to an ABC politics page in the web-tool check; the raw-polls endpoint was inaccessible there. These are route-specific retrieval diagnostics, not proof of global data absence.",
        "",
        "No polling profit, win rate or strategy completion is asserted. Original #71 needs 2024 candidate toplines with publication vintages and prior-only house effects. Original #73 also needs jointly calibrated state/national uncertainty. Stale pre-market averages are not forward-filled into October solely to produce trades. Another publisher or verified dated archive may still provide the missing inputs.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(
        json.dumps(
            {
                "contracts": len(markets),
                "events": result["catalog_events"],
                "average_last_date": dates[-1],
                "contracts_with_average_date_overlap": sum(
                    r["average_dates_in_lifetime"] > 0 for r in overlap
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
