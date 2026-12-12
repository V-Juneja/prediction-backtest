"""Build issued-forecast candidates; contractual start qualification remains separate."""

import csv
import io
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/mlb_weather_v1")


def utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def required_runtime(start):
    # Decision is start - 6h; the frozen assumed issuance delay is another 6h.
    latest = start - timedelta(hours=12)
    return latest.replace(hour=(latest.hour // 12) * 12, minute=0, second=0, microsecond=0)


def weather_vector(row):
    values = [float(row[k]) for k in ("tmp", "dpt", "wsp", "wdr")]
    t, d, speed, direction = values
    if not all(math.isfinite(x) for x in values) or not (-40 <= t <= 130 and -60 <= d <= 100 and 0 <= speed <= 100 and 0 <= direction <= 360):
        raise ValueError("Missing or implausible MOS weather")
    angle = math.radians(direction)
    return [(t - 70) / 10, (d - 50) / 10, -speed * math.cos(angle) / 10, -speed * math.sin(angle) / 10]


def main():
    spec = json.loads(Path("experiments/specs/mlb_weather_v1.json").read_text())
    records = list(RawStore().iter_records("mlb_weather_inputs_v1"))
    forecasts, games = {}, defaultdict(list)
    months, seasons = set(), set()
    for payload, meta in records:
        if meta["kind"] == "issued_mos_month":
            months.add(meta["params"]["sts"][:7])
            for row in csv.DictReader(io.StringIO(payload.decode())):
                if row["model"] != "GFS" or row["station"] != spec["weather_station"]:
                    raise ValueError("Wrong forecast model/station")
                runtime, valid = utc(row["runtime"]), utc(row["ftime"])
                if runtime.hour not in (0, 12):
                    continue
                key = runtime, valid
                value = tuple(row[k] for k in ("tmp", "dpt", "wsp", "wdr"))
                if key in forecasts and forecasts[key][0] != value:
                    raise ValueError("Conflicting MOS archive rows")
                forecasts[key] = value, meta["sha256"]
        elif meta["kind"] == "official_season_schedule":
            seasons.add(int(meta["params"]["startDate"][:4]))
            for day in json.loads(payload)["dates"]:
                for game in day["games"]:
                    if game["gameType"] != "R":
                        raise ValueError("Nonregular game in source query")
                    games[game["gamePk"]].append((game, meta["sha256"]))
    expected_months = {f"{y}-{m:02d}" for y in range(2023, 2027) for m in range(3, 11)}
    if seasons != set(range(2022, 2027)) or months != expected_months:
        raise ValueError("Registered source collection incomplete")
    selected, excluded, labels = [], Counter(), []
    for pk, versions in sorted(games.items()):
        final = {}
        for game, source_hash in versions:
            if game["status"]["abstractGameState"] != "Final" or game.get("isTie"):
                continue
            home, away = game["teams"]["home"], game["teams"]["away"]
            if "score" not in home or "score" not in away or home["score"] == away["score"]:
                continue
            signature = (game["gameDate"], game["venue"]["id"], home["team"]["id"], away["team"]["id"], home["score"], away["score"])
            final[signature] = game, source_hash
        if len(final) != 1:
            excluded["no_unique_final_game"] += 1
            continue
        game, source_hash = next(iter(final.values()))
        start = utc(game["gameDate"])
        completion_anchor = max(
            utc(value)
            for version, _ in versions
            for key, value in version.items()
            if key in ("gameDate", "resumeDate", "rescheduleDate") and value
        )
        home, away = game["teams"]["home"], game["teams"]["away"]
        base = {"game_pk": pk, "season": int(game["season"]), "start": start.isoformat(), "venue": game["venue"]["id"], "home_team": home["team"]["id"], "away_team": away["team"]["id"], "home_win": int(home["score"] > away["score"]), "label_available": (completion_anchor + timedelta(hours=48)).isoformat(), "source_schedule_sha256": source_hash, "multiple_schedule_rows": len(versions) > 1}
        labels.append(base)
        if base["season"] < 2023 or str(base["venue"]) not in spec["venues"]:
            continue
        runtime = required_runtime(start)
        valid = start.replace(minute=0, second=0, microsecond=0)
        valid += timedelta(hours=(-valid.hour) % 3)
        if valid < start:
            valid += timedelta(hours=3)
        if (runtime, valid) not in forecasts:
            excluded["missing_required_mos_row"] += 1
            continue
        value, forecast_hash = forecasts[runtime, valid]
        try:
            vector = weather_vector(dict(zip(("tmp", "dpt", "wsp", "wdr"), value)))
        except ValueError:
            excluded["invalid_weather_fields"] += 1
            continue
        selected.append(dict(base, decision=(start - timedelta(hours=6)).isoformat(), runtime=runtime.isoformat(), assumed_forecast_available=(runtime + timedelta(hours=6)).isoformat(), forecast_valid=valid.isoformat(), weather=vector, source_forecast_sha256=forecast_hash))
    result = {"complete": True, "scope": "Retrospective schedule candidates, not yet contract-qualified decisions or a performance test", "weather_rows": selected, "elo_label_candidates": labels, "excluded": dict(excluded), "weather_rows_by_season": dict(Counter(r["season"] for r in selected))}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source_inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("weather_rows", "elo_label_candidates")}))


if __name__ == "__main__":
    main()
