"""Verify every current compact-index pointer against immutable response bytes."""

import gzip
import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def main():
    db = sqlite3.connect("file:data/kalshi_compact/catalog.sqlite?mode=ro", uri=True)
    db.execute("BEGIN")
    expected = db.execute("SELECT count(*) FROM markets").fetchone()[0]
    checked = pages = 0
    failures = []
    for digest, path in db.execute("SELECT hash,path FROM pages"):
        pointers = db.execute(
            "SELECT ticker,row_index FROM markets WHERE page_hash=? ORDER BY row_index", (digest,)
        ).fetchall()
        if not pointers:
            continue
        payload = gzip.decompress(Path(path).read_bytes())
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError(f"Hash mismatch: {path}")
        rows = json.loads(payload)["markets"]
        for ticker, index in pointers:
            if not 0 <= index < len(rows) or rows[index]["ticker"] != ticker:
                failures.append(ticker)
            checked += 1
        pages += 1
    if checked != expected or failures:
        raise ValueError("Index verification failed")
    result = {
        "as_of": datetime.now(UTC).isoformat(),
        "contracts_checked": checked,
        "pages_checked": pages,
        "failures": failures,
        "status": "passed",
        "scope": "Raw content integrity and pointer alignment, not universe completeness or point-in-time validity",
    }
    Path("reports/kalshi/compact_catalog_integrity.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(json.dumps(result, indent=2))
    db.close()


if __name__ == "__main__":
    main()
