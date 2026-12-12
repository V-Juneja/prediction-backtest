"""Strict paired-candidate rows from a dated archived publisher CSV."""

import csv
import io
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore

OUT = Path("reports/kalshi/joint_poll_v1")
DATA = Path("data/derived/joint_poll_v1/polls.json")


def pair(rows):
    if len(rows) != 2 or {r["candidate_name"] for r in rows} != {"Kamala Harris", "Donald Trump"}:
        raise ValueError("missing_or_duplicate_candidate_pair")
    by_name = {r["candidate_name"]: r for r in rows}
    dem, rep = by_name["Kamala Harris"], by_name["Donald Trump"]
    if dem["party"] != "DEM" or rep["party"] != "REP":
        raise ValueError("candidate_party_conflict")
    fields = (
        "poll_id",
        "question_id",
        "state",
        "pollster",
        "pollster_id",
        "sample_size",
        "population",
        "subpopulation",
        "start_date",
        "end_date",
        "election_date",
        "stage",
        "cycle",
        "tracking",
        "hypothetical",
    )
    if dem.get("pollster_rating_id") != rep.get("pollster_rating_id"):
        raise ValueError("paired_pollster_rating_identity_conflict")
    if any(dem[k] != rep[k] for k in fields):
        raise ValueError("paired_question_metadata_conflict")
    if dem["cycle"] != "2024" or dem["stage"] != "general" or dem["election_date"] != "11/5/24":
        raise ValueError("wrong_election_or_stage")
    if dem["hypothetical"] != "false":
        raise ValueError("hypothetical_matchup")
    if dem["tracking"]:
        raise ValueError("tracking_without_update_vintage")
    if dem["subpopulation"] or dem["population"] not in ("lv", "rv", "a", "v"):
        raise ValueError("unsupported_population")
    start, end = [datetime.strptime(dem[k], "%m/%d/%y").date() for k in ("start_date", "end_date")]
    if not datetime(2024, 7, 22).date() <= start <= end <= datetime(2024, 11, 5).date():
        raise ValueError("fieldwork_outside_active_matchup")
    created = [datetime.strptime(r["created_at"], "%m/%d/%y %H:%M") for r in rows]
    if any(d.date() < end for d in created):
        raise ValueError("ingestion_predates_fieldwork_end")
    size = float(dem["sample_size"])
    if not math.isfinite(size) or size <= 0 or size != int(size):
        raise ValueError("invalid_or_missing_sample_size")
    d, r = float(dem["pct"]), float(rep["pct"])
    if not all(math.isfinite(v) and 0 <= v <= 100 for v in (d, r)) or d + r > 101:
        raise ValueError("invalid_candidate_shares")
    last_created = max(created)
    available = int(
        (datetime.combine(last_created.date(), datetime.min.time()) + timedelta(days=1))
        .replace(tzinfo=ZoneInfo("America/New_York"))
        .timestamp()
    )
    return {
        "question_id": dem["question_id"],
        "poll_id": dem["poll_id"],
        "pollster": dem["pollster"],
        "pollster_id": dem["pollster_id"],
        "rating_id": dem.get("pollster_rating_id") or "",
        "state": dem["state"] or "National",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "ingested": last_created.isoformat(),
        "available": available,
        "sample_size": int(size),
        "population": dem["population"],
        "dem_pct": d,
        "gop_pct": r,
        "margin": d - r,
    }


def main():
    sources = [
        (p, m)
        for p, m in RawStore().iter_records("fivethirtyeight_wayback_v1")
        if m.get("dataset") == "president_polls_2024"
    ]
    if len(sources) != 1:
        raise ValueError("Select one archived publisher snapshot")
    payload, meta = sources[0]
    rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
    groups = defaultdict(list)
    for r in rows:
        if r["candidate_name"] in ("Kamala Harris", "Donald Trump"):
            groups[r["question_id"]].append(r)
    polls, rejected = [], []
    for qid, values in sorted(groups.items()):
        try:
            polls.append(pair(values))
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"question_id": qid, "reason": str(exc)})
    result = {
        "polls": polls,
        "raw_rows": len(rows),
        "paired_questions_considered": len(groups),
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "source_sha256": meta["sha256"],
        "capture": meta["capture"],
        "source_url": meta["url"],
        "availability_assumption": "Ingestion timestamp interpreted as New York local; following midnight only. Reject flagged tracking and ingestion before fieldwork end. Timestamp immutability and post-ingestion corrections are not authenticated.",
        "scope": "Archived post-election source with an explicit ingestion-time proxy; not a verified historical publication-vintage feed or completed trading test",
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    summary = {
        k: result[k]
        for k in (
            "raw_rows",
            "paired_questions_considered",
            "rejection_counts",
            "source_sha256",
            "capture",
            "availability_assumption",
            "scope",
        )
    }
    summary.update(
        admitted_questions=len(polls),
        states=len({p["state"] for p in polls if p["state"] != "National"}),
        national_questions=sum(p["state"] == "National" for p in polls),
        earliest_fieldwork=min(p["start_date"] for p in polls),
        latest_fieldwork=max(p["end_date"] for p in polls),
    )
    (OUT / "input_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
