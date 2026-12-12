"""Reconcile extracted first-print rows to immutable DOL raw bytes and timing."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from pp.data.store import RawStore


def main():
    derived = Path("data/derived/claims_v1/first_releases.json")
    doc = json.loads(derived.read_text())
    raw = {
        meta["sha256"]: (payload, meta)
        for payload, meta in RawStore().iter_records("dol_claims_vintages")
        if meta.get("kind") == "release_pdf" and meta.get("http_status", 200) == 200
    }
    seen = set()
    for row in doc["releases"]:
        payload, meta = raw[row["raw_sha256"]]
        assert (
            payload.startswith(b"%PDF-")
            and hashlib.sha256(payload).hexdigest() == row["raw_sha256"]
        )
        assert meta["url"] == row["url"]
        filename = row["url"].rsplit("/", 1)[1].removesuffix(".pdf")
        assert datetime.strptime(filename, "%m%d%y").date().isoformat() == row["publication_date"]
        target = datetime.fromisoformat(row["target"]).date()
        assert target.weekday() == 5 and target not in seen
        seen.add(target)
        assert row["available"] - row["published"] == 86400
        assert (
            datetime.fromtimestamp(row["published"], UTC).date().isoformat()
            == row["publication_date"]
        )
        assert row["actual"] > 0 and row["actual"] % 1000 == 0
    out = Path("reports/kalshi/claims_calendar_v1")
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "status": "passed",
        "first_releases": len(seen),
        "missing_or_parse_errors": doc["errors"],
        "derived_sha256": hashlib.sha256(derived.read_bytes()).hexdigest(),
        "scope": "Raw-PDF hashes, unique Saturday targets, parsed timing and count grid; extraction parser tested separately, not original publication-byte authenticity",
    }
    (out / "vintage_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
