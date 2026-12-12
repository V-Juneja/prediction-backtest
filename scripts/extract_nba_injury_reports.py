"""Parse fixed official PDF slots, preserving unknown submissions and absences."""

import io
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pdfplumber

from pp.data.store import RawStore

SPEC = Path("experiments/specs/nba_injury_sources_v1.json")
OUT = Path("reports/kalshi/nba_injury_v1")
STATUSES = {"Out", "Available", "Questionable", "Probable", "Doubtful"}
TEAMS = {"AtlantaHawks", "BostonCeltics", "BrooklynNets", "CharlotteHornets", "ChicagoBulls", "ClevelandCavaliers", "DallasMavericks", "DenverNuggets", "DetroitPistons", "GoldenStateWarriors", "HoustonRockets", "IndianaPacers", "LAClippers", "LosAngelesLakers", "MemphisGrizzlies", "MiamiHeat", "MilwaukeeBucks", "MinnesotaTimberwolves", "NewOrleansPelicans", "NewYorkKnicks", "OklahomaCityThunder", "OrlandoMagic", "Philadelphia76ers", "PhoenixSuns", "PortlandTrailBlazers", "SacramentoKings", "SanAntonioSpurs", "TorontoRaptors", "UtahJazz", "WashingtonWizards"}


def parse_pdf(payload, meta):
    report_date = meta["report_date"]
    expected = datetime.strptime(report_date + " " + meta["slot"], "%Y-%m-%d %I_%M%p").replace(tzinfo=ZoneInfo("America/New_York"))
    rows, teams, team_clocks, seen = [], {}, {}, set()
    game_date = matchup = team = game_time = None
    with pdfplumber.open(io.BytesIO(payload)) as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            header = re.search(r"Injury Report: (\d+/\d+/\d+) (\d+:\d+ [AP]M)", page.extract_text())
            if header is None:
                raise ValueError("Missing printed report header")
            printed = datetime.strptime(" ".join(header.groups()), "%m/%d/%y %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
            if printed != expected:
                raise ValueError("Printed header disagrees with requested filename")
            words = page.extract_words()
            headings = {re.sub(r"\s", "", w["text"]): w["x0"] for w in words if 90 < w["top"] < 120}
            has_table_heading = "GameDate" in headings
            if page_number == 1 or has_table_heading:
                for name, coordinate in (("GameDate", 23), ("GameTime", 119), ("Matchup", 199), ("Team", 264), ("PlayerName", 424), ("CurrentStatus", 585), ("Reason", 666)):
                    if name not in headings or abs(headings[name] - coordinate) > 4:
                        raise ValueError("Unreviewed official PDF column layout")
            lines = defaultdict(list)
            for word in words:
                if re.fullmatch(r"Page\d+of\d+", re.sub(r"\s", "", word["text"])):
                    continue
                if (120 if has_table_heading else 80) < word["top"] < page.height - 30:
                    lines[round(word["top"], 1)].append(word)
            for _, line in sorted(lines.items()):
                cols = [" ".join(w["text"] for w in sorted(line, key=lambda w: w["x0"]) if lo <= w["x0"] < hi) for lo, hi in ((20, 115), (115, 195), (195, 260), (260, 420), (420, 580), (580, 660), (660, 840))]
                if re.fullmatch(r"\d{2}/\d{2}/\d{4}", cols[0]):
                    game_date = datetime.strptime(cols[0], "%m/%d/%Y").date().isoformat()
                if "@" in cols[2]:
                    matchup = cols[2]
                if cols[1]:
                    game_time = cols[1]
                if cols[3]:
                    team = cols[3]
                    if team not in TEAMS:
                        raise ValueError("Unrecognized team cell; do not carry footer or header as a team")
                    if not all((game_date, matchup)):
                        raise ValueError("Team without game identity")
                    teams[game_date, matchup, team] = "not_submitted" if "NOTYETSUBMITTED" in re.sub(r"\s", "", cols[4]) else "submitted"
                    team_clocks[game_date, matchup, team] = game_time
                if cols[5] not in STATUSES:
                    if cols[5] and "," in cols[4]:
                        raise ValueError("Unknown player status")
                    continue
                if not all((game_date, matchup, team, game_time, cols[4])) or "," not in cols[4]:
                    raise ValueError("Orphan player/status row")
                key = game_date, matchup, team, cols[4]
                if key in seen:
                    raise ValueError("Duplicate player/game status")
                seen.add(key)
                rows.append({"game_date": game_date, "matchup": matchup, "team": team, "name": cols[4], "status": cols[5], "game_time_text": game_time, "page": page_number})
    return {"report_time": expected.isoformat(), "source_sha256": meta["sha256"], "source_url": meta["url"], "rows": rows, "teams": [{"game_date": k[0], "matchup": k[1], "team": k[2], "submission": value, "game_time_text": team_clocks[k]} for k, value in teams.items()]}


def main():
    spec = json.loads(SPEC.read_text())
    records = list(RawStore().iter_records(spec["source"]))
    first, last = date.fromisoformat(spec["start_date"]), date.fromisoformat(spec["end_date"])
    expected_slots = {(str(first + timedelta(days=n)), slot) for n in range((last - first).days + 1) for slot in spec["slots_eastern"]}
    actual_slots = [(m["report_date"], m["slot"]) for _, m in records]
    if len(actual_slots) != len(set(actual_slots)) or not set(actual_slots) <= expected_slots:
        raise ValueError("Duplicate or unregistered report slots")
    reports, missing = [], []
    for payload, meta in records:
        if meta.get("http_status") == 404:
            missing.append(meta["url"])
            continue
        reports.append(parse_pdf(payload, meta))
    reports.sort(key=lambda r: r["report_time"])
    by_date = defaultdict(list)
    for report in reports:
        by_date[report["report_time"][:10]].append(report)
    changes = []
    for day, pair in sorted(by_date.items()):
        if len(pair) != 2:
            continue
        previous = {(r["game_date"], r["matchup"], r["team"], r["name"]): r for r in pair[0]["rows"]}
        for row in pair[1]["rows"]:
            key = row["game_date"], row["matchup"], row["team"], row["name"]
            if key in previous and previous[key]["status"] != "Out" and row["status"] == "Out":
                changes.append(dict(row, before_status=previous[key]["status"], earlier_report=pair[0]["report_time"], report_time=pair[1]["report_time"], assumed_available=(datetime.fromisoformat(pair[1]["report_time"]) + timedelta(minutes=15)).isoformat(), source_sha256=[pair[0]["source_sha256"], pair[1]["source_sha256"]]))
    result = {"complete": set(actual_slots) == expected_slots, "reports": reports, "missing_pdf_urls": missing, "candidate_out_transitions": changes, "scope": "Source candidates only; official availability is not starting-lineup confirmation. Game times, player identities, delayed prices and strength model remain to qualify."}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report_inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"complete": result["complete"], "reports": len(reports), "missing": len(missing), "out_transitions": len(changes)}))


if __name__ == "__main__":
    main()
