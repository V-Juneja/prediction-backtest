"""Resume a bounded fixed-week official source-discovery collection."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.audit_mlb_pitcher_history import stamp


def main():
    spec = json.loads(Path("experiments/specs/mlb_pitcher_discovery_v1.json").read_text())
    store, client = RawStore(), PoliteClient(min_interval=1)
    source = spec["source"]
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): (p, m) for p, m in store.iter_records(source)}
    prior = {(m["url"], json.dumps(m["params"], sort_keys=True)): (p, m) for p, m in store.iter_records("mlb_pitcher_discovery_v1")}
    requests = 0

    def fetch(name, url, params, meta):
        nonlocal requests
        key = url, json.dumps(params, sort_keys=True)
        if key in cache:
            return json.loads(cache[key][0])
        if shutil.disk_usage(".").free < spec["minimum_free_gib"] * 1024**3:
            raise RuntimeError("Free disk guard")
        if key in prior:
            payload, provenance = prior[key]
            meta["reused_source_sha256"] = provenance["sha256"]
        else:
            if requests >= spec["max_new_requests_per_invocation"]:
                raise RuntimeError("Request cap; resume cached collection")
            response = client.get(url, params=params)
            response.raise_for_status()
            payload = response.content
            requests += 1
        value = json.loads(payload)
        meta.update(url=url, params=params)
        store.write_raw(source, name, payload, meta)
        cache[key] = payload, meta
        return value

    day, end = date.fromisoformat(spec["cohort_start"]), date.fromisoformat(spec["cohort_end"])
    while day <= end:
        schedule = fetch(f"schedule-{day}", "https://statsapi.mlb.com/api/v1/schedule", {"sportId": 1, "date": str(day), "hydrate": "probablePitcher"}, {"kind": "official_schedule", "cohort": spec["selection"]})
        games = [g for d in schedule["dates"] for g in d["games"]]
        for game in games:
            pk = game["gamePk"]
            from datetime import datetime
            start = datetime.fromisoformat(game["gameDate"].replace("Z", "+00:00"))
            url = f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live"
            times = fetch(f"timestamps-{pk}", url + "/timestamps", {}, {"kind": "official_feed_timestamps", "game_pk": pk, "cohort_date": str(day)})
            if not isinstance(times, list) or len(times) != len(set(times)):
                raise ValueError("Unique timestamp list required")
            for timecode in sorted(times):
                if stamp(timecode) >= start:
                    continue
                feed = fetch(f"feed-{pk}-{timecode}", url, {"timecode": timecode}, {"kind": "official_feed_snapshot", "game_pk": pk, "timecode": timecode})
                if feed.get("gamePk") != pk:
                    raise ValueError("Game identity mismatch")
        print(day, "games", len(games), "new_requests", requests, flush=True)
        day += timedelta(days=1)


if __name__ == "__main__":
    main()
