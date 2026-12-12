"""SHA-pinned card versions selected before each retail forecast decision."""

import json
import shutil

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.collect_retail_releases import OUT
from scripts.extract_retail_releases import DATA
from scripts.retail_card_inputs import history, parse, select

SOURCE = "oi_retail_vintages_v1"


def main():
    data = json.loads(DATA.read_text())
    commits = history()
    selections = []
    needed = {}
    for release in data["first_releases"]:
        if release["decision"] is None:
            continue
        chosen = {}
        for kind, rows in commits.items():
            version = select(rows, release["decision"])
            chosen[kind] = version["sha"] if version else None
            if version:
                needed[(kind, version["sha"])] = version
        selections.append(
            {"target": release["target"], "decision": release["decision"], "versions": chosen}
        )
    store = RawStore()
    cache = {
        (m["kind_format"], m["commit_sha"]): (p, m)
        for p, m in store.iter_records(SOURCE)
        if m.get("kind") == "card_version_csv"
    }
    client = PoliteClient(min_interval=0.5)
    requested = 0
    hashes = {}
    for key, version in sorted(needed.items(), key=lambda item: item[1]["available"]):
        kind, sha = key
        if key not in cache:
            if requested >= 120 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            url = (
                "https://raw.githubusercontent.com/OpportunityInsights/EconomicTracker/"
                + sha
                + "/"
                + version["path"]
            )
            r = client.get(url)
            path = store.write_raw(
                SOURCE,
                kind + "-" + sha,
                r.content,
                {
                    "url": url,
                    "params": {},
                    "kind": "card_version_csv",
                    "kind_format": kind,
                    "commit_sha": sha,
                    "available": version["available"],
                    "author_date": version["author_date"],
                    "committer_date": version["committer_date"],
                },
            )
            parse(r.content, kind, version["available"])
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            cache[key] = r.content, meta
            requested += 1
            if requested % 10 == 0:
                print(requested, kind, version["committer_date"], flush=True)
        parse(cache[key][0], kind, version["available"])
        hashes[kind + ":" + sha] = cache[key][1]["sha256"]
    result = {
        "complete": True,
        "decisions": len(selections),
        "selections": selections,
        "versions": list(needed.values()),
        "source_sha256": hashes,
        "new_requests": requested,
        "scope": "SHA-pinned public repository versions with one-hour timestamp lag; missing pre-creation histories retained as missing, no current-file backfill",
    }
    (OUT / "card_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "complete": True,
                "decisions": len(selections),
                "versions": len(needed),
                "new_requests": requested,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
