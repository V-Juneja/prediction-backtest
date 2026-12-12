"""Independent source-timing, posterior and official-label checks for the joint model."""

import csv
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from scripts.extract_archived_538_polls import DATA, OUT
from scripts.kalshi_joint_poll_model import state_names


def cells(payload):
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [
                "".join(t.text or "" for t in e.findall(".//s:t", ns))
                for e in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("s:si", ns)
            ]
        result = {}
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        for c in root.findall(".//s:sheetData/s:row/s:c", ns):
            v = c.find("s:v", ns)
            if c.get("t") == "s" and v is not None:
                text = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in c.findall(".//s:t", ns))
            else:
                text = v.text if v is not None else None
            result[c.attrib["r"]] = text
    return result


def main():
    data = json.loads(DATA.read_text())
    polls = data["polls"]
    archived = [
        (p, m)
        for p, m in RawStore().iter_records("fivethirtyeight_wayback_v1")
        if m.get("dataset") == "president_polls_2024"
    ]
    assert len(archived) == 1 and archived[0][1]["sha256"] == data["source_sha256"]
    groups = defaultdict(list)
    for r in csv.DictReader(io.StringIO(archived[0][0].decode("utf-8-sig"))):
        if r["candidate_name"] in ("Kamala Harris", "Donald Trump"):
            groups[r["question_id"]].append(r)
    by_id = {p["question_id"]: p for p in polls}
    assert len(by_id) == len(polls)
    for p in polls:
        source = groups[p["question_id"]]
        assert len(source) == 2
        by_name = {r["candidate_name"]: r for r in source}
        assert float(by_name["Kamala Harris"]["pct"]) == p["dem_pct"]
        assert float(by_name["Donald Trump"]["pct"]) == p["gop_pct"]
        created = max(datetime.strptime(r["created_at"], "%m/%d/%y %H:%M") for r in source)
        expected = int(
            (datetime.combine(created.date(), datetime.min.time()) + timedelta(days=1))
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .timestamp()
        )
        assert p["available"] == expected
        assert all(not r["tracking"] and r["hypothetical"] == "false" for r in source)
        assert all(float(r["sample_size"]) == p["sample_size"] > 0 for r in source)
        assert p["rating_id"] == (source[0].get("pollster_rating_id") or "")
    cal = json.loads((OUT / "calibration.json").read_text())
    canonical = set(cal["prior_leans"])
    assert len(canonical) == 51 and max(cal["cycles"]) < 2024 and len(cal["cycles"]) >= 3
    for r in cal["state_cycle_residuals"]:
        assert r["state"] in canonical
        assert max(r["house_training_cycles"]) < r["cycle"]
    names = state_names()
    reverse = {v: k for k, v in names.items()} | {"National": "US"}
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    for f in forecasts:
        jurisdictions = f["jurisdictions"]
        mean = np.array(f["mean"])
        cov = np.array(f["covariance"])
        assert jurisdictions == ["US"] + sorted(canonical)
        assert np.allclose(cov, cov.T, atol=1e-10) and np.linalg.eigvalsh(cov).min() >= -1e-8
        assert np.isfinite(mean).all() and np.isfinite(cov).all() and (np.diag(cov) > 0).all()
        available = {
            p["question_id"]
            for p in polls
            if p["available"] <= f["decision"] and p["state"] in reverse
        }
        assert set(f["source_question_ids"]) == available
        for jurisdiction, agg in f["aggregates"].items():
            assert agg["pollsters"] >= (3 if jurisdiction == "US" else 2)
            for m in agg["members"]:
                for qid in m["question_ids"]:
                    p = by_id[qid]
                    assert qid in available and reverse[p["state"]] == jurisdiction
                    assert (
                        0
                        <= (
                            datetime.fromisoformat(f["date"]).date()
                            - datetime.fromisoformat(p["end_date"]).date()
                        ).days
                        <= 21
                    )
        for i, j in enumerate(jurisdictions):
            assert math.isclose(
                f["p_dem"][j], float(norm.cdf(mean[i] / math.sqrt(cov[i, i]))), abs_tol=1e-10
            )
            if i:
                joint = f["p_dem_national_and_state"][j]
                assert (
                    max(0, f["p_dem"]["US"] + f["p_dem"][j] - 1) - 1e-8
                    <= joint
                    <= min(f["p_dem"]["US"], f["p_dem"][j]) + 1e-8
                )
    votes = json.loads(Path("data/derived/joint_poll_v1/fec_vote_totals.json").read_text())
    workbooks = [
        (p, m)
        for p, m in RawStore().iter_records("fec_presidential_v1")
        if m["sha256"] == votes["source_sha256"]
    ]
    assert len(workbooks) == 1
    sheet = cells(workbooks[0][0])
    headers = {ref[:-1]: name for ref, name in sheet.items() if re.fullmatch("[A-Z]+1", ref)}
    candidate_columns = [c for c, name in headers.items() if name in votes["national"]]
    national = {name: 0 for name in votes["national"]}
    seen = set()
    for reference, state in sheet.items():
        if re.fullmatch(r"A\d+", reference) and state in votes["states"]:
            n = reference[1:]
            seen.add(state)
            for column in candidate_columns:
                name = headers[column]
                count = int(float(sheet.get(column + n) or 0))
                assert votes["states"][state][name] == count
                national[name] += count
    assert seen == set(votes["states"]) and len(seen) == 51 and national == votes["national"]
    result = {
        "status": "passed",
        "source_questions_checked": len(polls),
        "forecasts_checked": len(forecasts),
        "state_cycle_residuals": len(cal["state_cycle_residuals"]),
        "fec_states_checked": len(seen),
        "scope": "Derived values vs archived ingestion fields, older training cycles, posterior PSD/probability bounds and independent workbook labels; timestamp immutability and original rule versions unverified",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
