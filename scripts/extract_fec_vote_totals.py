"""Read-only official popular-vote totals bridge; use bundled openpyxl Python."""

import gzip
import hashlib
import io
import json
from pathlib import Path

from openpyxl import load_workbook


def main():
    base = json.loads(Path("data/derived/poll_aggregation_v1/fec_2024.json").read_text())
    payload = gzip.decompress(Path(base["raw_path"]).read_bytes())
    if hashlib.sha256(payload).hexdigest() != base["source_sha256"]:
        raise ValueError("Official workbook hash mismatch")
    sheet = load_workbook(io.BytesIO(payload), read_only=True, data_only=True).active
    rows = list(sheet.values)
    headers = rows[0]
    if (
        headers[:4]
        != ("STATE", "ELECTORAL VOTES", "ELECTORAL VOTE: TRUMP (R)", "ELECTORAL VOTE: HARRIS (D)")
        or headers[-1] != "TOTAL VOTES"
    ):
        raise ValueError("Unexpected FEC candidate layout")
    states = {}
    national = {name: 0 for name in headers[4:-1]}
    for row in rows[1:]:
        if row[0] not in base["states"]:
            continue
        votes = {name: int(row[i] or 0) for i, name in enumerate(headers) if name in national}
        if any(v < 0 for v in votes.values()):
            raise ValueError("Negative official votes")
        for name, value in votes.items():
            national[name] += value
        states[row[0]] = votes
    if len(states) != 51:
        raise ValueError("Incomplete popular-vote roster")
    winner = max(national, key=national.get)
    if winner not in ("HARRIS", "TRUMP"):
        raise ValueError("Unsupported observed winning party")
    out = Path("data/derived/joint_poll_v1/fec_vote_totals.json")
    out.write_text(
        json.dumps(
            {
                "states": states,
                "national": national,
                "popular_vote_winner_party": "Democratic" if winner == "HARRIS" else "Republican",
                "source_sha256": base["source_sha256"],
                "source_url": base["source_url"],
                "scope": "Official outcome labels only; never forecast features",
            },
            indent=2,
        )
        + "\n"
    )
    print(
        json.dumps(
            {
                "states": len(states),
                "national_harris": national["HARRIS"],
                "national_trump": national["TRUMP"],
                "winner": winner,
            }
        )
    )


if __name__ == "__main__":
    main()
