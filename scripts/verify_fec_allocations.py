"""Independent stdlib workbook allocation check for the derived outcome bridge."""

import io
import json
import xml.etree.ElementTree as ET
import zipfile

from pp.data.store import RawStore
from scripts.audit_poll_contracts import FEC
from scripts.collect_electoral_vote_reports import OUT

NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def main():
    derived = json.loads(FEC.read_text())
    matches = [
        (p, m)
        for p, m in RawStore().iter_records("fec_presidential_v1")
        if m["sha256"] == derived["source_sha256"]
    ]
    if len(matches) != 1:
        raise ValueError("Missing/ambiguous official workbook")
    payload, meta = matches[0]
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [
                "".join(t.text or "" for t in node.findall(".//s:t", NS))
                for node in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("s:si", NS)
            ]
        cells = {}
        root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        for c in root.findall(".//s:sheetData/s:row/s:c", NS):
            value = c.find("s:v", NS)
            if c.get("t") == "s" and value is not None:
                text = shared[int(value.text)]
            elif c.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in c.findall(".//s:t", NS))
            else:
                text = value.text if value is not None else None
            cells[c.attrib["r"]] = text
    assert [cells.get(f"{c}1") for c in "ABCD"] == [
        "STATE",
        "ELECTORAL VOTES",
        "ELECTORAL VOTE: TRUMP (R)",
        "ELECTORAL VOTE: HARRIS (D)",
    ]
    states = {}
    for reference, state in cells.items():
        if reference.startswith("A") and reference[1:].isdigit() and state in derived["states"]:
            n = reference[1:]
            total, r, d = [int(float(cells.get(c + n) or 0)) for c in "BCD"]
            states[state] = {"total": total, "Republican": r, "Democratic": d}
    assert states == derived["states"] and len(states) == 51
    assert sum(r["total"] for r in states.values()) == 538
    result = {
        "status": "passed",
        "states": 51,
        "electoral_votes": 538,
        "source_sha256": meta["sha256"],
        "scope": "Independent workbook cells vs derived official electoral allocation; not forecast features",
    }
    (OUT / "fec_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
