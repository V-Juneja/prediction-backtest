"""Inventory the immutable legacy snapshot without certifying its timing."""

import json
import math
from collections import Counter
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/sports_odds_feasibility_v1")


def implied(value):
    odds = float(value)
    if not math.isfinite(odds) or abs(odds) < 100:
        raise ValueError("Standard finite American odds required")
    return 100 / (odds + 100) if odds > 0 else -odds / (-odds + 100)


def main():
    records = list(RawStore().iter_records("local_sports_odds_v1"))
    snapshots = [(p, m) for p, m in records if m.get("kind") == "legacy_jsonl"]
    if len(snapshots) != 1:
        raise ValueError("Select exactly one frozen legacy snapshot")
    payload, meta = snapshots[0]
    rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
    providers, pairs = Counter(), []
    for row in rows:
        if "summary_timing" in row or "scoreboard_timing" in row:
            raise ValueError("New timestamped cohort needs separate review")
        for book in row.get("pickcenter") or []:
            provider = book.get("provider", {}).get("name", "unknown")
            providers[provider] += 1
            home = book.get("homeTeamOdds", {}).get("moneyLine")
            away = book.get("awayTeamOdds", {}).get("moneyLine")
            if home is None or away is None:
                continue
            a, b = implied(home), implied(away)
            pairs.append(
                {
                    "event_id": row["event_id"],
                    "provider": provider,
                    "nominal_timestamp": row["ts_utc"],
                    "start": row["start_utc"],
                    "home": row["home"],
                    "away": row["away"],
                    "home_no_vig": a / (a + b),
                    "overround": a + b - 1,
                    "eligible_timing": False,
                }
            )
    result = {
        "source_sha256": meta["sha256"],
        "rows": len(rows),
        "two_sided_pairs": len(pairs),
        "providers": dict(providers),
        "response_receipt_certified_rows": 0,
        "eligible_historical_signals": 0,
        "profit_per_trade": None,
        "pairs": pairs,
        "supporting_source_sha256": [m["sha256"] for _, m in records],
        "scope": "One frozen legacy local file; pre-request nominal timestamps are not response receipts. No timed trading-performance claim.",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    (OUT / "REPORT.md").write_text(
        "# Local sportsbook input feasibility (#56, #57)\n\n"
        f"Audited one existing November 29, 2026 JSONL file: {len(rows)} observations, {len(pairs)} two-sided moneyline pairs, providers {dict(providers)}, and zero separate response-receipt timestamps. Immutable bytes and timing documentation are preserved in local_sports_odds_v1.\n\n"
        "The owner project explicitly labels older single-timestamp rows as recorded before requests and uncertified for precise timing. Its current collector repair does not retroactively certify old rows. Provider quote times are unknown. A field named close does not establish a closing price or availability before a six-hour decision cutoff.\n\n"
        "No-vig arithmetic is computed as a data diagnostic only. Timed historical signals, matched Kalshi rules and entry quotes remain unverified. The three-independent-book consensus rule also lacks its required bookmaker panel. Both strategies remain unsupported for trading-performance claims; profit per trade is unavailable, not zero. This is an audit of the named file, not a global data-availability claim.\n"
    )
    print(json.dumps({k: v for k, v in result.items() if k != "pairs"}))


if __name__ == "__main__":
    main()
