"""Bounded first-release DOL PDFs; missing URLs and parse failures stay explicit."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import requests

from pp.data.http import PoliteClient
from pp.data.store import RawStore

SOURCE = "dol_claims_vintages"
OUT = Path("data/derived/claims_v1/first_releases.json")
PDF_PYTHON = Path(
    os.environ.get(
        "PP_CLAIMS_PDF_PYTHON",
        "/Users/vj/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3",
    )
)


def parse_first_page(text):
    text = " ".join(text.split())
    embargo = re.search(
        r"8:30\s*A\.?M\.?\s*\(Eastern\)\s*(?:Monday|Tuesday|Wednesday|Thursday|Friday),\s*([A-Za-z]+\s+\d{1,2},\s*\d{4})",
        text,
        re.IGNORECASE,
    )
    match = re.search(
        r"In the week ending ([A-Za-z]+\s+\d{1,2}),?\s+the advance figure for seasonally adjusted initial claims was ([\d,]+)",
        text,
        re.IGNORECASE,
    )
    if not embargo or not match:
        raise ValueError("Missing unambiguous first-release headline or embargo date")
    publication = datetime.strptime(embargo[1], "%B %d, %Y").replace(
        hour=8, minute=30, tzinfo=ZoneInfo("America/New_York")
    )
    target = datetime.strptime(match[1] + " " + str(publication.year), "%B %d %Y").date()
    if target > publication.date():
        target = target.replace(year=target.year - 1)
    if target.weekday() != 5 or not 0 < (publication.date() - target).days <= 14:
        raise ValueError("Invalid target week")
    actual = int(match[2].replace(",", ""))
    if not 0 < actual < 10000000:
        raise ValueError("Invalid count")
    return {
        "target": target.isoformat(),
        "publication_date": publication.date().isoformat(),
        "published": int(publication.timestamp()),
        "available": int((publication + timedelta(days=1)).timestamp()),
        "actual": actual,
    }


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.5)
    records = list(store.iter_records(SOURCE))
    cache = {m["url"]: (p, m) for p, m in records}
    urls = set()
    for payload, meta in records:
        if meta.get("kind") == "release_index":
            urls.update(
                "https://oui.doleta.gov" + path
                for path in re.findall(r'href="(/press/\d{4}/\d{6}\.pdf)"', payload.decode())
            )
    for payload, meta in store.iter_records("kalshi_economics_research_v1"):
        for m in json.loads(payload)["markets"]:
            if m["ticker"].startswith("KXJOBLESSCLAIMS-"):
                release = datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d")
                urls.add(release.strftime("https://oui.doleta.gov/press/%Y/%m%d%y.pdf"))
    if not urls:
        raise ValueError("No observed archive links or contract dates")
    prior = json.loads(OUT.read_text()) if OUT.exists() else {"releases": [], "errors": []}
    parsed = {row["raw_sha256"]: row for row in prior["releases"]}
    errors = []
    new = 0
    for url in sorted(urls):
        if url not in cache:
            if new >= 160 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded collection cap")
            status = 200
            try:
                r = client.get(url)
            except requests.HTTPError as exc:
                if exc.response is None or exc.response.status_code != 404:
                    raise
                r, status = exc.response, 404
            store.write_raw(
                SOURCE,
                "release-" + uuid4().hex,
                r.content,
                {"url": url, "params": {}, "kind": "release_pdf", "http_status": status},
            )
            cache[url] = (
                r.content,
                {
                    "url": url,
                    "http_status": status,
                    "sha256": hashlib.sha256(r.content).hexdigest(),
                },
            )
            new += 1
        payload, meta = cache[url]
        if meta.get("http_status", 200) != 200:
            errors.append({"url": url, "http_status": meta["http_status"]})
            continue
        digest = meta["sha256"]
        if digest not in parsed:
            result = subprocess.run(
                [str(PDF_PYTHON), "scripts/extract_claims_pdf_text.py"],
                input=payload,
                capture_output=True,
                check=True,
            )
            doc = json.loads(result.stdout)
            try:
                row = parse_first_page(doc["text"])
            except ValueError as exc:
                errors.append({"url": url, "error": str(exc)})
                continue
            row.update(raw_sha256=digest, url=url, pypdf_version=doc["pypdf_version"])
            parsed[digest] = row
        if len(parsed) % 10 == 0:
            print(len(parsed), "parsed", new, "new requests", flush=True)
    releases = sorted(parsed.values(), key=lambda row: row["published"])
    if len({r["target"] for r in releases}) != len(releases):
        raise ValueError("Duplicate target vintages; manual review required")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "releases": releases,
                "errors": errors,
                "source": "Original DOL first pages; headline advance seasonally adjusted initial claims only; 24-hour assumed availability lag",
                "extraction_code_sha256": hashlib.sha256(
                    Path("scripts/extract_claims_pdf_text.py").read_bytes()
                ).hexdigest(),
                "new_requests": new,
            },
            indent=2,
        )
    )
    print(
        "Complete", len(releases), "first releases", len(errors), "missing/parse errors", flush=True
    )


if __name__ == "__main__":
    main()
