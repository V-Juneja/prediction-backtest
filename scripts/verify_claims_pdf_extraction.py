"""Independent PDF engine cross-check of all parsed first-release headlines."""

import hashlib
import json
import subprocess
from pathlib import Path

from pp.data.store import RawStore
from scripts.collect_dol_claims_vintages import PDF_PYTHON, parse_first_page

OUT = Path("reports/kalshi/claims_calendar_v1/independent_pdf_verification.json")
PROGRAM = 'import io,json,sys,pdfplumber; p=pdfplumber.open(io.BytesIO(sys.stdin.buffer.read())); print(json.dumps({"text":p.pages[0].extract_text()}))'


def main():
    source = Path("data/derived/claims_v1/first_releases.json")
    rows = json.loads(source.read_text())["releases"]
    raw = {
        meta["sha256"]: payload
        for payload, meta in RawStore().iter_records("dol_claims_vintages")
        if meta.get("kind") == "release_pdf" and meta.get("http_status", 200) == 200
    }
    checked = []
    for row in rows:
        result = subprocess.run(
            [str(PDF_PYTHON), "-c", PROGRAM],
            input=raw[row["raw_sha256"]],
            capture_output=True,
            check=True,
        )
        independently_parsed = parse_first_page(json.loads(result.stdout)["text"])
        for key in ("target", "publication_date", "published", "available", "actual"):
            if independently_parsed[key] != row[key]:
                raise ValueError(f"Independent extraction disagreement: {row['url']} {key}")
        checked.append(row["raw_sha256"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "status": "passed",
                "reports": len(checked),
                "raw_sha256": checked,
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "independent_engine": "pdfplumber versus pypdf, shared strict headline parser",
                "scope": "Text extraction cross-check, not original archive-byte authenticity",
            },
            indent=2,
        )
    )
    print("Independent PDF extraction agreed on", len(checked), "reports")


if __name__ == "__main__":
    main()
