"""Bounded dated publisher daily reports; fieldwork dates are not availability."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from pp.data.http import PoliteClient
from pp.data.store import RawStore

SOURCE = "electoral_vote_polls_v1"
OUT = Path("reports/kalshi/poll_aggregation_v1")


def main():
    store = RawStore()
    cache = {
        m["report_date"]: (p, m)
        for p, m in store.iter_records(SOURCE)
        if m.get("kind") == "daily_report"
    }
    client = PoliteClient(min_interval=1)
    day, last = date(2024, 9, 1), date(2024, 11, 4)
    dates, hashes, requests = [], {}, 0
    while day <= last:
        text = day.isoformat()
        if text not in cache:
            if requests >= 100 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            url = (
                "https://www.electoral-vote.com/evp2024/Pres/Maps/" + day.strftime("%b%d") + ".html"
            )
            r = client.get(url)
            if "<html" not in r.text.lower() or "evp2024" not in r.text:
                raise ValueError("Unexpected daily-report body")
            path = store.write_raw(
                SOURCE,
                day.strftime("%Y%m%d"),
                r.content,
                {
                    "url": url,
                    "params": {},
                    "kind": "daily_report",
                    "report_date": text,
                    "availability_assumption": "Following midnight America/New_York; original receipt time unverified",
                },
            )
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            cache[text] = r.content, meta
            requests += 1
            if requests % 10 == 0:
                print(requests, text, flush=True)
        dates.append(text)
        hashes[text] = cache[text][1]["sha256"]
        day += timedelta(days=1)
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "complete": True,
        "reports": len(dates),
        "dates": dates,
        "raw_sha256": hashes,
        "new_requests": requests,
        "scope": "Dated retrospective publisher reports, not authenticated original feed receipts or executable quotes",
    }
    (OUT / "report_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("complete", "reports", "new_requests")}), flush=True)


if __name__ == "__main__":
    main()
