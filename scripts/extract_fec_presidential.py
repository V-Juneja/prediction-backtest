"""Read-only FEC workbook bridge; run with the bundled openpyxl Python."""

import gzip
import hashlib
import io
import json
from pathlib import Path

from openpyxl import load_workbook


def main():
    records = list(Path("data/raw/fec_presidential_v1").glob("*/*.json.gz"))
    if len(records) != 1:
        raise ValueError("Select one FEC workbook snapshot")
    path = records[0]
    payload = gzip.decompress(path.read_bytes())
    meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
    if hashlib.sha256(payload).hexdigest() != meta["sha256"]:
        raise ValueError("FEC raw hash mismatch")
    workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    if workbook.sheetnames != ["OFFICIAL 2024 PRES GE RESULTS"]:
        raise ValueError("Unexpected FEC sheet")
    rows = list(workbook.active.values)
    if rows[0][:4] != (
        "STATE",
        "ELECTORAL VOTES",
        "ELECTORAL VOTE: TRUMP (R)",
        "ELECTORAL VOTE: HARRIS (D)",
    ):
        raise ValueError("Unexpected official result columns")
    states = {}
    for row in rows[1:]:
        state = row[0]
        if isinstance(state, str) and len(state) == 2 and state.isupper():
            total, r, d = [int(v or 0) for v in row[1:4]]
            if total <= 0 or r + d != total or state in states:
                raise ValueError("Invalid official electoral allocation")
            states[state] = {"total": total, "Republican": r, "Democratic": d}
    if len(states) != 51 or sum(r["total"] for r in states.values()) != 538:
        raise ValueError("Incomplete state electoral allocation")
    out = Path("data/derived/poll_aggregation_v1/fec_2024.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "states": states,
                "source_sha256": meta["sha256"],
                "raw_path": str(path),
                "source_url": meta["url"],
                "scope": "Official electoral allocations for outcome audit only, never forecast features",
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps({"states": len(states), "electoral_votes": 538}))


if __name__ == "__main__":
    main()
