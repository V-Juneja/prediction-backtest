from copy import deepcopy
from datetime import UTC, datetime

import pytest

from scripts.extract_archived_538_polls import pair


def rows():
    common = {
        "poll_id": "P",
        "question_id": "Q",
        "state": "Arizona",
        "pollster": "Example",
        "pollster_id": "1",
        "sample_size": "1000",
        "population": "lv",
        "subpopulation": "",
        "start_date": "10/1/24",
        "end_date": "10/3/24",
        "election_date": "11/5/24",
        "stage": "general",
        "cycle": "2024",
        "tracking": "",
        "hypothetical": "false",
        "created_at": "10/5/24 14:00",
    }
    return [
        dict(common, candidate_name="Kamala Harris", party="DEM", pct="48"),
        dict(common, candidate_name="Donald Trump", party="REP", pct="49"),
    ]


def test_ingestion_date_not_fieldwork_sets_next_midnight_availability():
    r = pair(rows())
    assert datetime.fromtimestamp(r["available"], UTC).isoformat() == "2024-10-06T04:00:00+00:00"
    assert r["margin"] == -1 and r["sample_size"] == 1000


def test_tracking_or_reused_ingestion_is_rejected():
    r = rows()
    for value in r:
        value["tracking"] = "TRUE"
    with pytest.raises(ValueError, match="tracking"):
        pair(r)
    r = rows()
    for value in r:
        value["created_at"] = "10/2/24 14:00"
    with pytest.raises(ValueError, match="ingestion_predates"):
        pair(r)


def test_candidate_duplicates_and_metadata_conflicts_are_rejected():
    r = rows()
    with pytest.raises(ValueError, match="duplicate"):
        pair(r + [deepcopy(r[0])])
    r[1]["sample_size"] = "2000"
    with pytest.raises(ValueError, match="metadata_conflict"):
        pair(r)
