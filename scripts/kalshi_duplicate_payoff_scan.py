"""Conservative duplicate-definition scan of the compact non-combo catalog.

Exact final metadata equality is a candidate filter, not historical rule-version
proof. No titles-only, fuzzy or outcome-based matching is used.
"""

import gzip
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

FIELDS = (
    "market_type",
    "title",
    "subtitle",
    "yes_sub_title",
    "no_sub_title",
    "rules_primary",
    "rules_secondary",
    "strike_type",
    "floor_strike",
    "cap_strike",
    "functional_strike",
    "custom_strike",
    "expected_expiration_time",
    "latest_expiration_time",
    "occurrence_datetime",
    "notional_value_dollars",
    "early_close_condition",
    "settlement_bounds_type",
    "settlement_timer_seconds",
)


def signature(m):
    if not m.get("rules_primary") or not m.get("title") or m.get("market_type") != "binary":
        return None
    # A dated target is required; empty templates cannot establish identity.
    if not any(
        m.get(k)
        for k in ("occurrence_datetime", "expected_expiration_time", "latest_expiration_time")
    ):
        return None
    text = json.dumps({k: m.get(k) for k in FIELDS}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def main():
    db = sqlite3.connect("file:data/kalshi_compact/catalog.sqlite?mode=ro", uri=True)
    db.execute("BEGIN")
    first = {}
    groups = defaultdict(list)
    checked = admitted = 0
    page_hashes = []
    for digest, path in db.execute("SELECT hash,path FROM pages"):
        pointers = db.execute(
            "SELECT ticker,row_index FROM markets WHERE page_hash=?", (digest,)
        ).fetchall()
        if not pointers:
            continue
        payload = gzip.decompress(Path(path).read_bytes())
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError("Raw hash mismatch")
        rows = json.loads(payload)["markets"]
        page_hashes.append(digest)
        for ticker, index in pointers:
            m = rows[index]
            checked += 1
            if m["ticker"] != ticker:
                raise ValueError("Pointer mismatch")
            key = signature(m)
            if key is None:
                continue
            admitted += 1
            if key not in first:
                first[key] = ticker
            else:
                if not groups[key]:
                    groups[key].append(first[key])
                groups[key].append(ticker)
    out = Path("reports/kalshi/duplicate_payoff_scan_v1")
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "scope": "Exact-final-definition candidates only, not payoff proof or a completed execution backtest",
        "indexed_contracts_checked": checked,
        "admitted_contracts": admitted,
        "candidate_groups": len(groups),
        "matching_fields": FIELDS,
        "raw_page_sha256": page_hashes,
        "caveats": [
            "No historical contract-rule versions",
            "Equal metadata may omit economically material source details",
            "No price histories collected by this scan",
        ],
    }
    (out / "manifest.json").write_text(json.dumps(result, indent=2))
    (out / "candidates.json").write_text(json.dumps(dict(groups), indent=2))
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("indexed_contracts_checked", "admitted_contracts", "candidate_groups")
            }
        )
    )
    db.close()


if __name__ == "__main__":
    main()
