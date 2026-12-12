"""Re-decode original RDS, independently read PDF characters and audit fixed windows."""

import io
import json
import re
import tempfile
from collections import Counter, defaultdict
from datetime import datetime

import pandas as pd
import pdfplumber
import pyreadr

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT, STATUSES, TEAMS, parse_pdf


def character_rows(payload):
    result = []
    date = matchup = team = None
    with pdfplumber.open(io.BytesIO(payload)) as pdf:
        for page in pdf.pages:
            chars = page.chars
            header = "".join(c["text"] for c in sorted(chars, key=lambda c: (round(c["top"], 1), c["x0"])) if 90 < c["top"] < 120 and 20 < c["x0"] < 115)
            minimum_y = 120 if "GameDate" in re.sub(r"\s", "", header) else 80
            lines = defaultdict(list)
            for char in chars:
                if minimum_y < char["top"] < page.height - 30:
                    lines[round(char["top"], 1)].append(char)
            for _, line in sorted(lines.items()):
                line.sort(key=lambda c: c["x0"])
                whole = re.sub(r"\s", "", "".join(c["text"] for c in line))
                if re.fullmatch(r"Page\d+of\d+", whole):
                    continue
                cells = [re.sub(r"\s", "", "".join(c["text"] for c in line if lo <= c["x0"] < hi)) for lo, hi in ((20, 115), (115, 195), (195, 260), (260, 420), (420, 580), (580, 660))]
                if re.fullmatch(r"\d{2}/\d{2}/\d{4}", cells[0]):
                    date = datetime.strptime(cells[0], "%m/%d/%Y").date().isoformat()
                if "@" in cells[2]:
                    matchup = cells[2]
                if cells[3]:
                    assert cells[3] in TEAMS, cells[3]
                    team = cells[3]
                if cells[5] in STATUSES:
                    assert all((date, matchup, team, cells[4]))
                    result.append((date, matchup, team, cells[4], cells[5]))
    return Counter(result)


def main():
    store = RawStore()
    local = list(store.iter_records("local_nba_injury_inputs_v1"))
    original = {m["sha256"]: p for p, m in local if m["kind"] == "local_player_box_rds"}
    box_rows = 0
    for payload, meta in local:
        if meta["kind"] != "local_player_box_csv_export":
            continue
        with tempfile.NamedTemporaryFile(suffix=".rds") as f:
            f.write(original[meta["original_rds_sha256"]]); f.flush()
            decoded = next(iter(pyreadr.read_r(f.name).values()))
        columns = pd.read_csv(io.BytesIO(payload), nrows=0).columns.tolist()
        assert decoded[columns].to_csv(index=False, date_format="%Y-%m-%dT%H:%M:%S").encode() == payload
        box_rows += len(decoded)
    inputs = json.loads((OUT / "report_inputs.json").read_text())
    saved = {r["source_sha256"]: r for r in inputs["reports"]}
    pdfs, player_rows = 0, 0
    for source in ("nba_injury_reports_v1", "nba_injury_calibration_v1"):
        for payload, meta in store.iter_records(source):
            if meta["http_status"] != 200:
                continue
            report = saved.get(meta["sha256"]) or parse_pdf(payload, meta)
            expected = Counter((r["game_date"], r["matchup"], r["team"], re.sub(r"\s", "", r["name"]), r["status"]) for r in report["rows"])
            assert character_rows(payload) == expected, meta["url"]
            pdfs += 1
            player_rows += sum(expected.values())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    windows = {m["ticker"]: m["params"] for _, m in store.iter_records("kalshi_nba_injury_candles_v1") if m.get("kind") == "candles"}
    for row in audit["admitted"]:
        assert windows[row["ticker"]] == {"start_ts": int(pd.Timestamp(row["decision"]).timestamp()) + 3600, "end_ts": int(pd.Timestamp(row["start"]).timestamp()) - 1, "period_interval": 60}
    result = {"status": "passed", "independently_redecoded_box_rows": box_rows, "independently_character_parsed_pdfs": pdfs, "player_status_rows_checked": player_rows, "fixed_quote_windows": len(audit["admitted"]), "limitations": "Verifies immutable data conversion and extraction, not original public delivery or first announcement times."}
    (OUT / "source_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
